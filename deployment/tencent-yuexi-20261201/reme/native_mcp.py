"""Connect approved MCP entries using the installed AgentScope client and Toolkit."""

import asyncio
import json
import os
import re
import stat
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from agentscope.mcp import HttpMCPConfig, MCPClient, StdioMCPConfig
from agentscope.message import ToolCallBlock
from agentscope.state import AgentState
from agentscope.tool import Toolkit
from jsonschema import Draft202012Validator

NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")
CONFIG = Path("/opt/mio-yuexi/reme/mcp-services.json")
CREDENTIALS = Path("/var/lib/mio-yuexi-reme/mcp-credentials")


def private_json(path, *, credential=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags), encoding="utf-8") as stream:
        mode = os.fstat(stream.fileno())
        if not stat.S_ISREG(mode.st_mode) or mode.st_mode & (0o077 if credential else 0o022):
            raise PermissionError("unsafe MCP configuration mode")
        if credential and mode.st_uid not in (0, os.geteuid()):
            raise PermissionError("unsafe MCP credential owner")
        if not credential and mode.st_uid != 0:
            raise PermissionError("MCP configuration must be operator owned")
        if mode.st_size > 16000:
            raise ValueError("MCP configuration too large")
        return json.load(stream)


def connection(entry, credentials=CREDENTIALS):
    if not isinstance(entry, dict) or not NAME.fullmatch(entry.get("name", "")):
        raise ValueError("invalid MCP service name")
    kind = entry.get("transport")
    fields = {"name", "transport", "allowed_tools", "credential"}
    allowed = entry.get("allowed_tools")
    if (
        not isinstance(allowed, list) or not 1 <= len(allowed) <= 32
        or any(not isinstance(name, str) or not NAME.fullmatch(name) for name in allowed)
        or len(set(allowed)) != len(allowed)
    ):
        raise ValueError("invalid MCP tool allowlist")

    secret = {}
    if "credential" in entry:
        label = entry["credential"]
        if not isinstance(label, str) or not NAME.fullmatch(label):
            raise ValueError("invalid MCP credential reference")
        secret = private_json(credentials / (label + ".json"), credential=True)
        if not isinstance(secret, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) or not k or "\r" in v or "\n" in v
            for k, v in secret.items()
        ):
            raise ValueError("invalid private connection fields")

    if kind == "stdio":
        if set(entry) - (fields | {"command", "args", "cwd"}):
            raise ValueError("invalid stdio settings")
        command, args, cwd = entry.get("command"), entry.get("args", []), entry.get("cwd")
        if (
            not isinstance(command, str) or not Path(command).is_absolute()
            or not isinstance(args, list) or not all(isinstance(x, str) for x in args)
            or (cwd is not None and (not isinstance(cwd, str) or not Path(cwd).is_absolute()))
        ):
            raise ValueError("invalid MCP program")
        config = StdioMCPConfig(command=command, args=args, cwd=cwd, env=secret)
    elif kind == "https":
        target = entry.get("url", "")
        url = urlsplit(target)
        if (
            set(entry) - (fields | {"url"}) or url.scheme != "https" or not url.hostname
            or url.username or url.password or url.query or url.fragment
        ):
            raise ValueError("invalid MCP HTTPS endpoint")
        config = HttpMCPConfig(url=target, headers=secret, timeout=3.0)
    else:
        raise ValueError("unsupported MCP transport")
    return MCPClient(
        name=entry["name"], is_stateful=True, mcp_config=config,
        enable_tools=allowed, execution_timeout=3.0,
    )


@asynccontextmanager
async def toolkit(entries):
    if len(entries) > 8 or len({entry["name"] for entry in entries}) != len(entries):
        raise ValueError("invalid MCP service catalog")
    async with AsyncExitStack() as stack:
        clients = []
        for entry in entries:
            client = connection(entry)
            stack.push_async_callback(client.close)
            await client.connect()
            clients.append(client)
        yield Toolkit(mcps=clients)


def approved_services(path=CONFIG):
    try:
        config = private_json(path)
    except FileNotFoundError:
        return []
    if not isinstance(config, dict) or set(config) != {"services"} or not isinstance(config["services"], list):
        raise ValueError("invalid MCP catalog")
    return config["services"]


async def definitions(tools):
    schemas = await tools.get_tool_schemas()
    selected = [s for s in schemas if s["function"]["name"].startswith("mcp__")]
    if len(json.dumps(selected).encode()) > 14000:
        raise ValueError("MCP schema budget")
    return selected


async def invoke(tools, name, args, call_id, expected_schema):
    """Invoke only the schema pinned by the signed planner."""
    current = {item["function"]["name"]: item for item in await definitions(tools)}
    if name not in current or current[name] != expected_schema:
        raise PermissionError("MCP authorization or schema changed")
    schema = current[name]["function"]["parameters"]
    if not isinstance(args, dict) or len(json.dumps(args).encode()) > 4000:
        raise ValueError("MCP arguments exceed budget")
    if set(args) - set(schema.get("properties", {})):
        raise ValueError("unknown MCP argument")
    Draft202012Validator(schema).validate(args)
    result = None
    async for event in tools.call_tool(
        ToolCallBlock(id=call_id, name=name, input=json.dumps(args)), AgentState()
    ):
        result = event
    if result is None:
        raise ValueError("MCP returned no result")
    return result
