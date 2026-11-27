"""Isolated interoperability probe for installed AgentScope and ReMe MCP."""

import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from native_mcp import definitions, invoke, toolkit


async def main():
    app = Path("/opt/mio-yuexi/reme")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "workspace" / "digest").mkdir(parents=True)
        (root / "workspace" / "digest" / "sample.md").write_text("fixture only")
        entry = {
            "name": "reme", "transport": "stdio", "command": sys.executable,
            "args": [str(app / "guard_server.py")], "cwd": tmp,
            "allowed_tools": ["memory_fetch", "memory_history", "memory_create",
                              "memory_update", "memory_trash", "memory_restore"],
        }
        async with toolkit([entry]) as tools:
            schemas = await definitions(tools)
            names = sorted(s["function"]["name"] for s in schemas)
            assert len(names) == 6
            name = "mcp__reme__memory_fetch"
            schema = next(s for s in schemas if s["function"]["name"] == name)
            result = await invoke(tools, name, {"path": "digest/sample.md"}, "probe", schema)
            native = result.model_dump(mode="json")
            assert "fixture only" in json.dumps(native)
            print(json.dumps({"reme_tools": names, "result_fields": sorted(native), "fetch": "passed"}))
        server = root / "fixture.py"
        server.write_text("""
from mcp.server.fastmcp import FastMCP
mcp = FastMCP('fixture')
@mcp.tool()
def unit_label(number: int) -> str:
    return f'test-unit-{number}'
@mcp.tool()
def hidden() -> str:
    return 'this tool is not authorized'
mcp.run()
""")
        entry = {"name": "fixture", "transport": "stdio", "command": sys.executable,
                 "args": [str(server)], "cwd": tmp, "allowed_tools": ["unit_label"]}
        async with toolkit([entry]) as tools:
            schemas = await definitions(tools)
            name = "mcp__fixture__unit_label"
            assert [s["function"]["name"] for s in schemas] == [name]
            try:
                await invoke(tools, name, {"number": "7"}, "bad", schemas[0])
            except Exception as error:
                assert type(error).__name__ == "ValidationError"
            else:
                raise AssertionError("invalid arguments accepted")
            result = await invoke(tools, name, {"number": 7}, "probe", schemas[0])
            assert "test-unit-7" in json.dumps(result.model_dump(mode="json"))
            print(json.dumps({"discovered": name, "execution": "passed", "unauthorized_hidden": True}))


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=25))
