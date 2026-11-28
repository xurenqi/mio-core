"""Adapter from native MCP discovery to the existing signed queue."""

import asyncio
import json
import subprocess
import time
from pathlib import Path

from mcp_planning import EXTERNAL, external_model_result

APP = Path("/opt/mio-yuexi/reme")
PYTHON = "/home/ubuntu/reme-pilot.UMyR14/venv/bin/python"


def worker(root, payload, expires):
    remaining = expires - time.time()
    if not 0 < remaining <= 5:
        raise PermissionError("invalid MCP execution lease")
    proc = subprocess.run(
        [PYTHON, str(APP / "mcp_worker.py")],
        input=json.dumps({"root": str(root), **payload}, ensure_ascii=False),
        text=True, capture_output=True, cwd=root,
        env={"PATH": "/usr/bin:/bin", "HOME": str(root), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        timeout=remaining, check=False,
    )
    if proc.returncode or len(proc.stdout.encode()) > 12000 or time.time() >= expires:
        raise RuntimeError("native MCP operation did not complete")
    return json.loads(proc.stdout)


def model_payload(root, state, scope, expires, owner=None, epoch=None):
    data = {"messages": state["messages"], "scope": scope}
    if state.get("idle_cognition"):
        return dict(data, mcp_tools=[])
    from notebook_tools import focused_catalog as notebook_focus
    focused_notebook=notebook_focus(state,scope)
    if focused_notebook is not None:
        data["mcp_tools"]=focused_notebook
        state["mcp_tools"]=focused_notebook
        return data
    from active_compaction import NAME, requested, can_offer, tool_schema
    offer = can_offer(state, owner, epoch) and len(state.get("calls", [])) < (4 if scope == "write" else 2)
    # Text matching is only an optional focus preference.
    if requested(state) and (offer or NAME in state.get("calls", [])):
        catalog = [asyncio.run(tool_schema())] if offer else []
        data["mcp_tools"] = catalog
        state["mcp_tools"] = catalog
        return data
    if owner is not None and epoch is not None:
        from cognition_proposal import focused_catalog
        focused = focused_catalog(state, owner, epoch)
        if focused is not None:
            if offer and focused:
                focused.append(asyncio.run(tool_schema()))
            data["mcp_tools"] = focused
            state["mcp_tools"] = focused
            return data
    if not (APP / "mcp-services.json").is_file():
        return data
    catalog = worker(root, {"action": "discover"}, expires)
    from resident_host import require_bridge
    bridge = require_bridge()
    if bridge.root != root.resolve():
        raise PermissionError("MCP discovery owner mismatch")
    future = asyncio.run_coroutine_threadsafe(bridge.session.list_tools(), bridge.loop)
    try:
        search = next(tool for tool in future.result(timeout=max(.01, expires - time.time())).tools
                      if tool.name == "search")
    except Exception:
        future.cancel()
        raise
    query = search.inputSchema["properties"]["query"]
    catalog.append({"type": "function", "function": {
        "name": "search", "description": search.description or "Search active memory",
        "parameters": {"type": "object", "properties": {"query": query},
                       "required": ["query"], "additionalProperties": False},
    }})
    if owner is not None and epoch is not None:
        from cognition_proposal import append_schema
        append_schema(state, root, owner, epoch, catalog)
    if offer:
        catalog.append(asyncio.run(tool_schema()))
    from notebook_tools import append as append_notebook
    append_notebook(state,scope,catalog)
    data["mcp_tools"] = catalog
    state["mcp_tools"] = catalog
    return data


def read_batch(result, state, legacy):
    """Validate the entire legacy read-only batch before staging any action."""
    from copy import deepcopy
    from reme_schema import READ, bounded
    message = result["message"]
    calls = message.get("tool_calls")
    if (result.get("finish_reason") != "tool_calls" or message.get("role") != "assistant"
            or not isinstance(calls, list) or len(calls) < 2
            or len(state.get("calls", [])) + len(calls) > 2
            or state.get("idle_cognition") or state.get("pending") or state.get("read_batch_pending")):
        raise ValueError("invalid read batch or retrieval budget")
    catalog = {t["function"]["name"] for t in state.get("mcp_tools", [])}
    work = deepcopy(state)
    pending = []
    for call in calls:
        name = call["function"]["name"]
        if name not in READ or name not in catalog:
            raise PermissionError("read batch tool not offered or not read-only")
        one = {"finish_reason": "tool_calls",
               "message": {"role": "assistant", "content": "", "tool_calls": [call]}}
        legacy(one, work, "read")
        pending.append(work.pop("pending"))
        work["calls"].append(name)  # simulate budget only; no action or receipt
        work["messages"] = list(state["messages"])
    work["calls"] = list(state["calls"])
    work["messages"].append({k: message[k] for k in ("role", "content", "tool_calls") if k in message})
    work["pending"] = pending[0]
    work["read_batch_pending"] = pending[1:]
    work["kind"] = "tool"
    bounded(work)
    return {"state": work}


def advance_read_batch(state):
    """Called only after the current signed read has a confirmed result."""
    pending = state.get("read_batch_pending")
    if pending:
        state["pending"] = pending.pop(0)
        state["kind"] = "tool"
        if not pending:
            state.pop("read_batch_pending")


def model_result_or_legacy(result, state, scope, legacy):
    calls = result["message"].get("tool_calls") or []
    if not calls:
        return legacy(result, state, scope)
    if len(calls) > 1 and scope == "read" and state.get("chat") and not state["chat"].get("write_allowed"):
        return read_batch(result, state, legacy)
    name = calls[0]["function"]["name"]
    catalog = {item["function"]["name"]: item for item in state.get("mcp_tools", [])}
    if not EXTERNAL.fullmatch(name):
        if "mcp_tools" in state and name not in catalog:
            raise PermissionError("tool was not offered under this permit")
        return legacy(result, state, scope)
    if name not in catalog:
        raise PermissionError("tool was not offered under this permit")
    return external_model_result(result, state, catalog[name], 4 if scope == "write" else 2)


def complete_external(queue, owner, job_id, attempt, permit, root, state, bounded):
    pending = state["pending"]

    def effect():
        result = worker(root, {"action": "invoke", **pending}, permit["expires"])
        state["messages"].append({"role": "tool", "tool_call_id": pending["id"],
                                  "content": json.dumps(result, ensure_ascii=False)})
        state["calls"].append(pending["name"])
        state.pop("pending")
        state["kind"] = "model"
        bounded(state)
        queue.save_data(job_id, state)
        return {"tool": pending["name"], "isError": result["isError"]}

    queue.commit(owner, job_id, attempt, permit, effect)
