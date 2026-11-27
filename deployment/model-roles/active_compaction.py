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
from context_adapter import compact
from context_model import SummaryModel, count_text, provider
from memory_layer_config import layer_settings
from memory_layer_policy import protected_turn_start

NAME = "mcp__yuexi__compact_memory"


def requested(state):
    message = (state.get("chat") or {}).get("message", "")
    return bool(
        re.search(r"^(?:请|帮我|现在|主动)?(?:立即)?(?:压缩|整理)|请.{0,12}(?:压缩|整理)|^(?:please )?(?:compact|consolidate)\b", message.strip(), re.I)
        and not re.search(r"不要|别|无需|不必|引用|示例|do not|don't|never|example", message, re.I)
    )


async def registration(layer: Literal["L3.1", "L3.2"]):
    """When explicitly asked, compress older chat context or plan episodic consolidation."""
    return layer


async def tool_schema():
    tools = Toolkit(tools=[FunctionTool(registration, name=NAME)])
    return next(s for s in await tools.get_tool_schemas() if s["function"]["name"] == NAME)


def run(queue, owner, job_id, attempt, permit, root, core_token):
    import agent
    from auto_memory_job import corpus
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

    async def l31():
        conversation = state["chat"]["conversation"]
        current, previous, rows = context_store.load(owner, conversation)
        old_summary = previous["text"] if previous else ""
        keep = layer_settings().recent_turns
        split = protected_turn_start(rows, keep)
        if not split:
            return {"status": "protected_only"}
        older_tokens = count_text(old_summary) + sum(count_text(row["content"]) + 6 for row in rows[:split])
        budget = min(state["context"]["budget"], max(16, older_tokens - 1))

        def deepseek(payload):
            response = agent.core_call(
                "tools/call", {"name": "yuexi_analyze", "arguments": {
                    "prompt": "[YUEXI_CONTEXT_SUMMARY_V1]\n" + json.dumps(payload, ensure_ascii=False),
                }}, core_token,
            )
            return json.loads("\n".join(
                part["text"] for part in response["content"] if part.get("type") == "text"
            ))

        result = await compact(rows, old_summary, model=SummaryModel(lambda payload: provider(deepseek, payload)),
                               permit=permitted, budget=budget, reserve=max(1, budget // 4),
                               timeout=8, recent_turns=keep)
        return {"status": result.status, "model_calls": result.model_calls,
                "commit": (conversation, current, previous, result, rows) if result.status == "compacted" else None}

    async def execute():
        if not await permitted():
            return {"status": "expired"}
        if layer == "L3.1":
            return await l31()
        docs = corpus(root)
        if docs is None:
            return {"status": "pending_review"}
        if not await permitted():
            return {"status": "expired"}
        proposal = await asyncio.to_thread(plan, docs)
        return {"status": proposal["state"], "proposal": proposal if proposal["state"] == "proposed" else None}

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
        if details.get("commit"):
            try:
                context_store.commit(owner, *details["commit"])
            except (PermissionError, ValueError):
                status = "stale"
        if details.get("proposal"):
            state["compaction_proposal"] = details["proposal"]
        state["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps({
            "status": status, "layer": layer,
        })})
        state["calls"].append(NAME)
        state["context"]["summary_calls"] += details.get("model_calls", 0)
        state.pop("pending", None)
        state["kind"] = "model"
        queue.save_data(job_id, state)
        return {"tool": NAME, "status": status}

    # Timeout or stale authorization must not commit a summary or proposal.
    if time.time() >= permit["expires"]:
        details = {"status": "expired", "model_calls": details.get("model_calls", 0)}
        with queue.tx():
            if check():
                receipt = save()
                queue.db.execute(
                    "UPDATE jobs SET state='queued',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                    (json.dumps(receipt), job_id),
                )
        return
    queue.commit(owner, job_id, attempt, permit, save)
