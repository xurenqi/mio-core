"""Install revised cognition boundaries on the live signed Yuexi runtime."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent
MODULES = (
    "cognition_context.py", "cognition_prompts.py", "cognition_proposal.py",
    "context_runtime.py", "context_store.py", "auto_memory.py", "auto_memory_extraction.py",
    "auto_memory_job.py", "memory_change_job.py", "memory_change_review.py",
    "memory_maintenance_plan.py", "memory_layers.py", "active_compaction.py",
)


def patches():
    sources = {APP / name: (HERE / name).read_text() for name in MODULES}
    for name in ("memory_change_review.py", "memory_layers.py"):
        path = APP / name
        sources[path] = sources[path].replace("public_settings", "review_ready").replace(
            'review_ready()["glm_enabled"]', "review_ready()",
        )

    file = APP / "memory_maintenance_job.py"
    maintenance = file.read_text().replace("from context_model import review_ready", "from model_roles import available")
    maintenance = maintenance.replace("review_ready()", "available('compression')")
    sources[file] = maintenance

    path = APP / "memory_layers.py"
    sources[path] = sources[path].replace("from context_model import count_text, review_ready",
        "from context_model import count_text\nfrom model_roles import available").replace(
        "configured = review_ready()", "configured = available('compression')")

    file = APP / "chat_adapter.py"
    chat = file.read_text()
    marker = "   try:after_chat(q,owner,q.job(owner,jid),chat['request_key'],owner_root(owner))\n"
    chat = once(chat, marker, marker + """   except (Denied,StorageError,PermissionError,ValueError,OSError):pass
   try:
    from auto_memory import stage_archived_sources
    from model_roles import available
    with q.tx():
     job=q.job(owner,jid);q.auth(owner,'read',job['epoch'])
     latest=q.data(jid)
     if latest.get('cognition_candidate'):
      r['auto_memory_ready']=True
     elif available('compression') and not latest.get('auto_memory'):
      batch=stage_archived_sources(owner,chat['conversation'],job['epoch'])
      if batch:
       latest['auto_memory']=batch;q.save_data(jid,latest);r['auto_memory_ready']=True
""")
    sources[file] = chat

    file = APP / "signed_mcp.py"
    mcp = file.read_text()
    mcp = once(mcp, "def model_payload(root, state, scope, expires):",
               "def model_payload(root, state, scope, expires, owner=None, epoch=None):")
    marker = '    data["mcp_tools"] = catalog\n    state["mcp_tools"] = catalog\n    return data'
    mcp = once(mcp, marker, """    if owner is not None and epoch is not None:
        from cognition_proposal import append_schema
        append_schema(state, root, owner, epoch, catalog)
""" + marker)
    sources[file] = mcp

    file = APP / "reme_execution.py"
    worker = file.read_text()
    worker = once(worker, "model_payload(owner_root(owner),state,r['scope'],permit['expires'])",
                  "model_payload(owner_root(owner),state,r['scope'],permit['expires'],owner,r['epoch'])")
    marker = "  if state['kind']=='external_tool':\n"
    worker = once(worker, marker, marker + """   from cognition_proposal import NAME as COGNITION_TOOL,run as propose_cognition
   if state['pending']['name']==COGNITION_TOOL:
    propose_cognition(q,owner,jid,attempt,permit,owner_root(owner));return
""")
    sources[file] = worker

    for path, source in sources.items():
        compile(source, str(path), "exec")
    return sources


if __name__ == "__main__":
    prompt_directory = APP / "cognition-prompts"
    import sys
    checked = "--check" in sys.argv
    def including_prompts():
        files = patches()
        for path in (HERE / "cognition-prompts").glob("*.txt"):
            files[prompt_directory / path.name] = path.read_text()
        return files
    if not checked:
        prompt_directory.mkdir(mode=0o755, exist_ok=True)
        prompt_directory.chmod(0o755)
    # The release helper compiles Python files; UTF-8 prompt files are data.
    release.patches = including_prompts
    release.BACKUP = APP.parent / "cognition-routing-backup"
    release.main()
