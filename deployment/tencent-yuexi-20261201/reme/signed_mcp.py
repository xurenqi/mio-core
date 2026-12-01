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


def discovery_stamp(root, owner, epoch, scope):
    # Same task, same owner/scope/epoch and unchanged operator-controlled files.
    # Never store connection settings or private values in the task.
    files = []
    for name in ("mcp-services.json", "guard_server.py", "search_server.py", "mcp_worker.py", "native_mcp.py"):
        st = (APP / name).stat()
        files.append([st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_mode, st.st_uid, st.st_gid])
    return [str(root.resolve()), owner, epoch, scope, files]


def model_payload(root, state, scope, expires, owner=None, epoch=None, *, self_note_allowed=False):
    data = {"messages": state["messages"], "scope": scope}
    if state.get("idle_cognition"):
        state["mcp_tools"]=[]
        return dict(data, mcp_tools=[])
    chat = bool(state.get("chat"))
    previous = state.get("mcp_tools", [])
    stamp = discovery_stamp(root, owner, epoch, scope) if chat and (APP / "mcp-services.json").is_file() else None
    from auto_memory import settings_revision
    revision = settings_revision(owner, epoch) if chat and owner is not None and epoch is not None else None
    eligibility = [bool(self_note_allowed), revision]
    same = stamp is not None and state.get("mcp_discovery_stamp") == stamp
    # Preserve the last model-facing definitions only for a final answer under
    # the same current authorization. The executable catalog is always empty.
    # Chat uses the union of currently eligible tools, not a keyword-focused subset.
    from active_compaction import NAME, can_offer, tool_schema
    compact_allowed = can_offer(state, owner, epoch)
    if not (APP / "mcp-services.json").is_file():
        return data
    from resident_host import require_bridge
    bridge = require_bridge()
    if bridge.root != root.resolve():
        raise PermissionError("MCP discovery owner mismatch")
    # Reuse only fixed, local guard schemas within this task; external
    # services are discovered again, and resident availability is checked.
    from reme_schema import FIELDS, READ
    expected = (set(FIELDS) if scope == "write" else set(READ)) - {"search"}
    base = [t for t in previous if t["function"]["name"] in expected]
    reusable = False
    if same and {t["function"]["name"] for t in base} == expected:
        from native_mcp import approved_services
        reusable = not approved_services()
    if not 0 < expires - time.time() <= 5:
        raise PermissionError("invalid MCP discovery lease")
    catalog = list(base) if reusable else worker(root, {"action": "discover"}, expires)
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
    if compact_allowed:
        catalog.append(asyncio.run(tool_schema()))
    from notebook_tools import append as append_notebook
    append_notebook(state,scope,catalog)
    from l33_notes import offer as offer_note
    if self_note_allowed:
        offer_note(state,catalog)
        from auto_memory import settings_revision
        if settings_revision(owner,epoch) is not None:
            from autonomous_save import offer as offer_autonomous
            offer_autonomous(state,catalog)
    from chat_l4 import offer as offer_l4
    offer_l4(state,owner,catalog)
    from reme_schema import TOOLS, READ
    legacy={item["function"]["name"] for item in TOOLS}
    catalog=[item for item in catalog if scope=="write" or item["function"]["name"] not in legacy or item["function"]["name"] in READ]
    if state.get("chat"):
        catalog.sort(key=lambda item:item["function"]["name"])
    data["mcp_tools"] = catalog
    state["mcp_tools"] = catalog
    if chat:
        state["mcp_discovery_stamp"] = stamp
        state["mcp_eligibility"] = eligibility
    return data


def read_batch(result,state,scope,legacy):
    """Validate each offered call before attempting any action."""
    from copy import deepcopy
    from reme_schema import READ,bounded
    from notebook_tools import NAMES
    from chat_l4 import NAME as L4
    from jsonschema import Draft202012Validator
    message=result["message"];calls=message["tool_calls"]
    if (result.get("finish_reason")!="tool_calls" or message.get("role")!="assistant"
        or not 2<=len(calls)<=8 or state.get("idle_cognition") or state.get("pending")):
        raise ValueError("invalid chat tool batch")
    catalog={x["function"]["name"]:x for x in state.get("mcp_tools",[])}
    work=deepcopy(state);pending=[]
    for call in calls:
        name=call["function"]["name"]
        if name not in catalog:raise PermissionError("tool was not offered")
        external=EXTERNAL.fullmatch(name) and not name.startswith("mcp__yuexi__")
        if name not in READ and name not in NAMES and name!=L4 and not external:
            raise PermissionError("terminal tool requires its own response")
        single={"finish_reason":"tool_calls","message":{"role":"assistant","content":"","tool_calls":[call]}}
        model_result_or_legacy(single,work,scope,legacy)
        action=work.pop("pending")
        if "schema" in action:
            Draft202012Validator(action["schema"]["function"]["parameters"]).validate(action["args"])
        pending.append({"kind":work["kind"],"action":action})
        work["messages"]=list(state["messages"])
    work["messages"].append({k:message[k] for k in ("role","content","tool_calls") if k in message})
    work["read_batch_pending"]=pending
    advance_read_batch(work);bounded(work)
    return {"state":work}


def advance_read_batch(state):
    pending=state.get("read_batch_pending")
    if not pending:return
    item=pending.pop(0)
    state["pending"]=item.get("action",item)
    state["kind"]=item.get("kind","tool")
    if not pending:state.pop("read_batch_pending")


def model_result_or_legacy(result, state, scope, legacy):
    calls = result["message"].get("tool_calls") or []
    if not calls:
        return legacy(result, state, scope)
    if len(calls)>1 and state.get("chat"):
        return read_batch(result,state,scope,legacy)
    name = calls[0]["function"]["name"]
    catalog = {item["function"]["name"]: item for item in state.get("mcp_tools", [])}
    if not EXTERNAL.fullmatch(name):
        if "mcp_tools" in state and name not in catalog:
            raise PermissionError("tool was not offered under this permit")
        return legacy(result, state, scope)
    if name not in catalog:
        raise PermissionError("tool was not offered under this permit")
    return external_model_result(result, state, catalog[name], 64 if state.get("chat") else (4 if scope == "write" else 2))


def complete_external(queue, owner, job_id, attempt, permit, root, state, bounded):
    pending = state["pending"]

    def effect():
        result = worker(root, {"action": "invoke", **pending}, permit["expires"])
        state["messages"].append({"role": "tool", "tool_call_id": pending["id"],
                                  "content": json.dumps(result, ensure_ascii=False)})
        state["calls"].append(pending["name"])
        state.pop("pending")
        state["kind"] = "model"
        advance_read_batch(state)
        bounded(state)
        queue.save_data(job_id, state)
        return {"tool": pending["name"], "isError": result["isError"]}

    queue.commit(owner, job_id, attempt, permit, effect)
