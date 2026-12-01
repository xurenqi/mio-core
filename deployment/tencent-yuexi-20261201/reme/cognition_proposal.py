"""DS can submit a sourced L2 proposal under the explicit automatic-memory grant."""

import asyncio
import hashlib
import json
import re
from typing import Literal

from agentscope.tool import FunctionTool, Toolkit
from cognition_context import L2, active_cognition
from context_store import recent_turns
from memory_change_review import digest, stage
from memory_layer_policy import L2_CHARACTER_LIMIT

NAME = "mcp__yuexi__propose_cognition"


def proposal(operation: Literal["revise", "retire"], content: str, reason: str, evidence: list[str]):
    """Propose replacement or retirement of L2. Exact user evidence quote or #id:quote."""


async def schema():
    tools = Toolkit(tools=[FunctionTool(proposal, name=NAME)])
    return next(item for item in await tools.get_tool_schemas() if item["function"]["name"] == NAME)


def append_schema(state, root, owner, epoch, catalog):
    from auto_memory import settings_revision
    if state.get("chat") and not state.get("cognition_candidate") and settings_revision(owner, epoch) is not None:
        catalog.append(asyncio.run(schema()))


def focused_catalog(state, owner, epoch):
    """Reserve explicit cognition rounds for a proposal or a direct answer."""
    from auto_memory import settings_revision
    source = (state.get("chat") or {}).get("message", "")
    if not re.search(r"L2|长期认知|自主思考", source, re.I):
        return None
    if settings_revision(owner, epoch) is None:
        return None
    return [] if state.get("cognition_candidate") else [asyncio.run(schema())]


def bind_evidence(quotes, sources):
    if len(set(quotes)) != len(quotes):
        raise PermissionError("duplicate cognition evidence")
    proof = []
    for quote in quotes:
        explicit = re.fullmatch(r"#([1-9][0-9]{0,17}):(.+)", quote, re.S)
        excerpt = explicit.group(2) if explicit else quote
        matched = [source for source in sources if excerpt in source["quote"]]
        if explicit:
            matched = [source for source in matched if source.get("turn_id") == int(explicit.group(1))]
        else:
            current = [source for source in matched if "request_key" in source]
            if current:
                matched = current
        if len(matched) != 1:
            raise PermissionError("cognition evidence must identify a unique original turn")
        proof.append({**matched[0], "excerpt": excerpt})
    return proof


def run(queue, owner, job_id, attempt, permit, root):
    from auto_memory import settings_revision
    job = queue.job(owner, job_id)
    state = queue.data(job_id)
    pending = state["pending"]
    args = pending["args"]
    if set(args) != {"operation", "content", "reason", "evidence"}:
        raise ValueError("invalid cognition proposal fields")
    operation, content, reason, evidence = (args[k] for k in ("operation", "content", "reason", "evidence"))
    if (
        operation not in ("revise", "retire") or not isinstance(content, str)
        or (operation == "retire" and content) or (operation == "revise" and not content.strip())
        or len(content) > L2_CHARACTER_LIMIT or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500
        or not isinstance(evidence, list) or not 1 <= len(evidence) <= 3
        or any(not isinstance(item, str) or not 1 <= len(item) <= 1000 for item in evidence)
    ):
        raise ValueError("invalid cognition proposal")
    if state.get("chat") is None or state.get("cognition_candidate"):
        raise PermissionError("proposal needs a live conversation")

    def effect():
        revision = settings_revision(owner, job["epoch"])
        if revision is None:
            raise PermissionError("cognition opt-in required")
        conversation = state["chat"]["conversation"]
        session, turns = recent_turns(owner, conversation)
        sources = [{"turn_id": item["id"], "quote": item["user"]} for item in turns]
        current = state["chat"].get("message")
        if current:
            sources.append({"request_key": state["chat"]["request_key"], "quote": current})
        proof = bind_evidence(evidence, sources)
        live = active_cognition(root)
        live_path = root / "workspace" / L2
        if operation == "retire" and not live_path.exists():
            raise ValueError("no active cognition to retire")
        if live == content:
            raise ValueError("proposal does not change cognition")
        expected = hashlib.sha256(live.encode()).hexdigest() if live_path.exists() else "missing"
        name = "memory_trash" if operation == "retire" else ("memory_create" if expected == "missing" else "memory_update")
        payload = {"path": L2, "expected_revision": expected}
        if name != "memory_trash":
            payload["content"] = content
        source = json.dumps(proof, ensure_ascii=False)
        candidate = {
            "tool": name, "args": payload, "source": source, "source_sha": digest(source),
            "reason": reason, "cognition": {"conversation": conversation,
                "generation": session["generation"], "settings_revision": revision},
        }
        stage(owner, job_id, job["epoch"], candidate)
        state["cognition_candidate"] = True
        state["messages"].append({"role": "tool", "tool_call_id": pending["id"],
            "content": '{"state":"pending_review","effective":false}'})
        state["calls"].append(NAME)
        state.pop("pending", None)
        state["kind"] = "model"
        queue.save_data(job_id, state)
        return {"cognition": "pending_review"}

    queue.commit(owner, job_id, attempt, permit, effect)
