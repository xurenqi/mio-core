"""Shared contract for model-facing discovered tools."""

import json
import re

EXTERNAL = re.compile(r"mcp__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+")


def discovered_schemas(payload, legacy, read_names):
    supplied = payload.get("mcp_tools")
    if supplied is None:
        return [t for t in legacy if payload["scope"] == "write" or t["function"]["name"] in read_names]
    if not isinstance(supplied, list) or len(supplied) > 40 or len(json.dumps(supplied).encode()) > 10000:
        raise ValueError("invalid discovered tool catalog")
    legacy_names = {t["function"]["name"] for t in legacy}
    seen = set()
    result = []
    for item in supplied:
        if not isinstance(item, dict) or set(item) != {"type", "function"} or item["type"] != "function":
            raise ValueError("invalid tool schema")
        function = item["function"]
        name = function.get("name")
        if (
            not isinstance(name, str) or len(name) > 64 or name in seen
            or (name not in legacy_names and not EXTERNAL.fullmatch(name))
            or not isinstance(function.get("parameters"), dict)
        ):
            raise ValueError("invalid discovered tool name or parameters")
        seen.add(name)
        if payload["scope"] == "write" or name in read_names or EXTERNAL.fullmatch(name):
            result.append(item)
    return result


def external_model_result(result, state, schema, limit):
    message = result["message"]
    calls = message.get("tool_calls") or []
    if result["finish_reason"] != "tool_calls" or message.get("role") != "assistant" or len(calls) != 1:
        raise ValueError("one authorized tool call required")
    call = calls[0]
    function = call["function"]
    call_id = call["id"]
    if (
        not isinstance(call_id, str) or not 1 <= len(call_id) <= 200 or call_id in state["seen"]
        or function["name"] != schema["function"]["name"]
        or not isinstance(function["arguments"], str) or len(function["arguments"].encode()) > 4000
        or len(state["calls"]) >= limit
    ):
        raise PermissionError("external tool replay or budget")
    args = json.loads(function["arguments"])
    if not isinstance(args, dict):
        raise ValueError("invalid external arguments")
    state["messages"].append({k: message[k] for k in ("role", "content", "tool_calls") if k in message})
    state["seen"].append(call_id)
    state["pending"] = {"name": function["name"], "args": args, "id": call_id, "schema": schema}
    state["kind"] = "external_tool"
    return {"state": state}
