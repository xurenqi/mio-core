"""Explicit chat compaction via the existing Toolkit and signed task queue."""

import asyncio
import json
import re
import time
from typing import Literal

from agentscope.message import ToolCallBlock
from agentscope.state import AgentState
from agentscope.tool import FunctionTool, Toolkit

import context_store
from context_model import count_text

NAME = "mcp__yuexi__compact_memory"


def requested(state):
    message = (state.get("chat") or {}).get("message", "")
    return bool(
        not re.search(r"L3\.1|旧上下文|历史上下文|旧对话", message, re.I)
        and re.search(r"^(?:月汐|月)[，,、：:\s]*?(?:请|帮我|现在|主动|试试)?(?:立即)?(?:压缩|整理|清理)|^(?:请|帮我|现在|主动)?(?:立即)?(?:压缩|整理)|请.{0,12}(?:压缩|整理)|^(?:please )?(?:compact|consolidate)\b", message.strip(), re.I)
        and not re.search(r"不要|别|无需|不必|引用|示例|do not|don't|never|example", message, re.I)
    )


def can_offer(state, owner, epoch):
    from auto_memory import settings_revision
    return bool(owner is not None and epoch is not None
                and not state.get("idle_cognition")
                and (state.get("chat") or {}).get("conversation")
                and NAME not in state.get("calls", [])
                and not state.get("maintenance_candidate")
                and settings_revision(owner, epoch) is not None)


def validate_call(state, owner, epoch):
    call = state.get("pending") or {}
    offered = any(t.get("function", {}).get("name") == NAME
                  for t in state.get("mcp_tools", []))
    if not can_offer(state, owner, epoch) or not offered or call.get("name") != NAME or call.get("args") != {"layer": "L3.2"}:
        raise PermissionError("authorized L3.2 compaction tool required")


async def registration(layer: Literal["L3.2"]):
    """Plan consolidation of L3.2 when useful or requested. Use sparingly, respect user instructions, and distinguish proposals from committed changes."""
    return layer


async def tool_schema():
    tools = Toolkit(tools=[FunctionTool(registration, name=NAME)])
    return next(s for s in await tools.get_tool_schemas() if s["function"]["name"] == NAME)


def run(queue, owner, job_id, attempt, permit, root, core_token):
    """Record a validated request for the local background planner and finish chat."""
    from auto_memory import settings_revision
    state = queue.data(job_id)
    job = queue.job(owner, job_id)
    validate_call(state, owner, job["epoch"])

    def stage():
        validate_call(state, owner, job["epoch"])
        revision = settings_revision(owner, job["epoch"])
        if revision is None:
            raise PermissionError("automatic memory disabled")
        from model_roles import available
        from reme_runtime import FLAG
        import os

        delegation = queue.one(
            """SELECT 1 FROM delegated_owners d JOIN jobs j ON j.owner=d.owner
               WHERE j.id=? AND j.epoch=d.epoch AND d.expires>? AND j.rowid>d.start_row""",
            job_id, queue.clock(),
        )
        can_schedule = (delegation is not None and available("compression")
                        and os.environ.get("MIO_YUEXI_DELEGATED_TASKS") == "1"
                        and FLAG.read_text().strip() == "formal-write"
                        and queue.has_capacity())
        status = "accepted_for_background" if can_schedule else "background_unavailable"
        if can_schedule:
            state["maintenance_requested_revision"] = revision
        finish(state, status)
        state.update(kind="complete", answer=(
            "已登记 L3.2 整理请求，月汐会在后台检查，整理结果以任务回执为准。"
            if can_schedule else
            "当前无法受理 L3.2 后台整理请求。"
        ))
        queue.save_data(job_id, state)
        return {"tool": NAME, "status": status}

    return queue.commit(owner, job_id, attempt, permit, stage, final=True)


def finish(state, status, reason=None, metrics=None):
    """Pair the original chat tool call and resume chat without committing memory."""
    call = state["pending"]
    state["messages"].append({"role": "tool", "tool_call_id": call["id"],
        "content": json.dumps({"status": status, "layer": "L3.2",
                                **({"reason": reason} if reason else {}),
                                **(metrics or {})})})
    state["calls"].append(NAME)
    state.pop("pending", None)
    state.pop("maintenance_active", None)
    state["kind"] = "model"


def run_legacy(queue, owner, job_id, attempt, permit, root, core_token):
    from auto_memory_job import corpus
    from auto_memory import settings_revision
    from memory_maintenance_plan import plan, l2_reference, l31_reference

    state = queue.data(job_id)
    call = state["pending"]
    args = call["args"]
    job = queue.job(owner, job_id)
    validate_call(state, owner, job["epoch"])
    layer = args["layer"]

    def check():
        current = queue.job(owner, job_id)
        queue.auth(owner, job["scope"], job["epoch"])
        return current["state"] == "running" and current["attempt"] == attempt

    async def permitted():
        return check() and time.time() < permit["expires"]

    async def execute():
        if not await permitted():
            return {"status": "expired"}
        if layer == "L3.1":
            return {"status": "raw_window_no_compression"}
        from l32_transfer import maintenance_corpus
        docs = maintenance_corpus(root)
        if docs is None:
            return {"status": "pending_review"}
        if not await permitted():
            return {"status": "expired"}
        try:
            reference = l2_reference(owner, root)
            if not await permitted():
                return {"status": "expired"}
            from task_notebook import reference as notebook_reference
            with queue.tx():
                if not await permitted():return {"status":"expired"}
                notes=notebook_reference(queue.db,owner,docs)
                recent=l31_reference(owner,state["chat"]["conversation"])
            if not await permitted():return {"status":"expired"}
            proposal = await asyncio.to_thread(plan, docs, l2=reference, owner=owner, notebook=notes, l31=recent)
        except Exception as exc:
            from memory_maintenance_plan import MaintenancePlanError
            return {"status": "failed", "reason": str(exc) if isinstance(exc, MaintenancePlanError) else type(exc).__name__}
        return {"status": proposal["state"],
                "proposal": proposal if proposal["state"] == "proposed" else None,
                "documents": docs if proposal["state"] == "proposed" else None}

    details = {}

    async def invoke(layer: Literal["L3.1", "L3.2"]):
        details.update(await execute())
        return details["status"]

    async def use_toolkit():
        tools = Toolkit(tools=[FunctionTool(invoke, name=NAME)])
        async for _ in tools.call_tool(
            ToolCallBlock(id=call["id"], name=NAME, input=json.dumps(args)), AgentState()
        ):
            pass

    try:
        asyncio.run(use_toolkit())
    except Exception:
        details = {"status": "failed", "reason": "tool_execution_failed"}

    def save():
        status = details.get("status", "failed")
        result = details.get("proposal")
        revision = settings_revision(owner, job["epoch"])
        if result and revision is not None:
            from memory_change_job import stage_organizer
            state["maintenance_corpus_sha"] = stage_organizer(
                owner, job_id, job["epoch"], revision, result, details["documents"], notebook_db=queue.db,
            )
            state["maintenance_candidate"] = True
            status = "pending_guarded_commit"
        elif result:
            status = "authorization_required"
        state["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps({
            "status": status, "layer": layer, **({"reason": details["reason"]} if details.get("reason") else {}),
        })})
        if details.get("reason"):
            state["maintenance_error"] = details["reason"]
        state["calls"].append(NAME)
        state["context"]["summary_calls"] += details.get("model_calls", 0)
        state.pop("pending", None)
        state["kind"] = "model"
        queue.save_data(job_id, state)
        return {"tool": NAME, "status": status}

    # A result may be staged after the provider deadline while the same job and
    # grant remain active. This path cannot mutate formal memory.
    if time.time() >= permit["expires"]:
        with queue.tx():
            if check():
                receipt = save()
                queue.db.execute(
                    "UPDATE jobs SET state='queued',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                    (json.dumps(receipt), job_id),
                )
        return
    queue.commit(owner, job_id, attempt, permit, save)
