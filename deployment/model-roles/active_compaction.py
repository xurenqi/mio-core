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
        and re.search(r"^(?:请|帮我|现在|主动)?(?:立即)?(?:压缩|整理)|请.{0,12}(?:压缩|整理)|^(?:please )?(?:compact|consolidate)\b", message.strip(), re.I)
        and not re.search(r"不要|别|无需|不必|引用|示例|do not|don't|never|example", message, re.I)
    )


async def registration(layer: Literal["L3.2"]):
    """When explicitly asked, plan consolidation only for Layer L3.2 short-term memory."""
    return layer


async def tool_schema():
    tools = Toolkit(tools=[FunctionTool(registration, name=NAME)])
    return next(s for s in await tools.get_tool_schemas() if s["function"]["name"] == NAME)


def run(queue, owner, job_id, attempt, permit, root, core_token):
    from auto_memory_job import corpus
    from auto_memory import settings_revision
    from memory_maintenance_plan import plan

    state = queue.data(job_id)
    call = state["pending"]
    args = call["args"]
    if not requested(state) or set(args) != {"layer"} or args["layer"] not in ("L3.1", "L3.2"):
        raise PermissionError("explicit compaction request required")
    layer = args["layer"]
    job = queue.job(owner, job_id)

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
        docs = corpus(root)
        if docs is None:
            return {"status": "pending_review"}
        if not await permitted():
            return {"status": "expired"}
        conversation = state["chat"]["conversation"]
        snapshot, recent = context_store.recent_turns(owner, conversation)
        archived = []
        if len(recent) == 5:
            archived = context_store.archive_turns(
                owner, conversation, before=recent[0]["id"], count_text=count_text, max_tokens=3200,
                generation=snapshot["generation"],
            )["turns"]
        proposal = await asyncio.to_thread(plan, docs, archive=archived)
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
        details = {"status": "failed"}

    def save():
        status = details.get("status", "failed")
        result = details.get("proposal")
        revision = settings_revision(owner, job["epoch"])
        if result and revision is not None:
            from memory_change_job import stage_organizer
            state["maintenance_corpus_sha"] = stage_organizer(
                owner, job_id, job["epoch"], revision, result, details["documents"],
            )
            state["maintenance_candidate"] = True
            status = "pending_guarded_commit"
        elif result:
            status = "authorization_required"
        state["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps({
            "status": status, "layer": layer,
        })})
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
