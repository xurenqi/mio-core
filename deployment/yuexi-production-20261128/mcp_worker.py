"""Short-lived native discovery/execution inside the existing queue lease."""

import asyncio
import json
import sys
from pathlib import Path

from native_mcp import approved_services, definitions, invoke, toolkit

APP = Path("/opt/mio-yuexi/reme")


def reme_entries(root):
    base = {"transport": "stdio", "command": sys.executable, "cwd": str(root)}
    return [
        {**base, "name": "reme_guard", "args": [str(APP / "guard_server.py")],
         "allowed_tools": ["memory_fetch", "memory_history", "memory_create", "memory_update",
                           "memory_trash", "memory_restore"]},
    ]


async def execute(data):
    entries = approved_services()
    if any(entry["name"] in ("reme_guard", "reme_search", "yuexi") for entry in entries):
        raise ValueError("reserved MCP connection name")
    if data["action"] == "discover":
        async with toolkit(reme_entries(Path(data["root"])) + entries) as tools:
            catalog = await definitions(tools)
        for item in catalog:
            function = item["function"]
            function["name"] = function["name"].removeprefix("mcp__reme_guard__")
        return catalog
    if data["action"] != "invoke":
        raise ValueError("unknown MCP operation")
    entries = [entry for entry in entries if data["name"].startswith("mcp__" + entry["name"] + "__")]
    if len(entries) != 1:
        raise PermissionError("MCP service unavailable")
    async with toolkit(entries) as tools:
        result = await invoke(tools, data["name"], data["args"], data["id"], data["schema"])
    payload = result.model_dump(mode="json")
    answer = " ".join(item["text"] for item in payload["content"]
                      if item.get("type") == "text" and isinstance(item.get("text"), str))
    if len(answer.encode()) > 6000:
        raise ValueError("MCP result budget")
    return {"isError": str(payload["state"]).lower() not in ("done", "success"), "answer": answer}


if __name__ == "__main__":
    try:
        result = asyncio.run(asyncio.wait_for(execute(json.load(sys.stdin)), timeout=4))
        print(json.dumps(result, ensure_ascii=False), flush=True)
    except Exception:
        # Never emit raw connection errors to callers or the model.
        raise SystemExit(1) from None
