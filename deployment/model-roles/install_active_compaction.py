"""Wire explicit owner-requested compaction into native Toolkit and signed actions."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    worker = (APP / "reme_execution.py").read_text()
    marker = "  if state['kind']=='external_tool':\n"
    worker = once(worker, marker, marker + """   from active_compaction import NAME as COMPACTION_TOOL,run as run_compaction
   if state['pending']['name']==COMPACTION_TOOL:
    run_compaction(q,owner,jid,attempt,permit,owner_root(owner),core_token);return
""")
    gateway = (APP / "signed_mcp.py").read_text()
    marker = '    if not (APP / "mcp-services.json").is_file():\n'
    gateway = once(gateway, marker, """    from active_compaction import NAME, requested, tool_schema
    if requested(state):
        catalog = [] if NAME in state["calls"] else [asyncio.run(tool_schema())]
        data["mcp_tools"] = catalog
        state["mcp_tools"] = catalog
        return data
""" + marker)
    mcp_worker = (APP / "mcp_worker.py").read_text()
    mcp_worker = once(mcp_worker, '("reme_guard", "reme_search")', '("reme_guard", "reme_search", "yuexi")')
    files = {
        APP / "reme_execution.py": worker,
        APP / "signed_mcp.py": gateway,
        APP / "mcp_worker.py": mcp_worker,
        APP / "active_compaction.py": (HERE / "active_compaction.py").read_text(),
    }
    for path, source in files.items():
        compile(source, str(path), "exec")
    return files


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "active-compaction-backup"
    release.main()
