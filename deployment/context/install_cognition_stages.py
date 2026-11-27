"""Install targeted fixes on the existing cognition runtime."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    modules = (
        "cognition_proposal.py", "auto_memory_job.py", "memory_change_job.py",
        "memory_maintenance_job.py", "memory_layers.py", "active_compaction.py",
    )
    files = {APP / name: (HERE / name).read_text() for name in modules}
    path = APP / "signed_mcp.py"
    marker = '    if not (APP / "mcp-services.json").is_file():\n'
    files[path] = once(path.read_text(), marker, """    if owner is not None and epoch is not None:
        from cognition_proposal import focused_catalog
        focused = focused_catalog(state, owner, epoch)
        if focused is not None:
            data["mcp_tools"] = focused
            state["mcp_tools"] = focused
            return data
""" + marker)
    path = APP / "chat_adapter.py"
    marker = "   try:after_chat(q,owner,q.job(owner,jid),chat['request_key'],owner_root(owner))\n"
    chat = once(path.read_text(), marker, """   due=None
   try:due=after_chat(q,owner,q.job(owner,jid),chat['request_key'],owner_root(owner))
""")
    marker = "     if latest.get('cognition_candidate'):\n      r['auto_memory_ready']=True\n"
    files[path] = once(chat, marker, """     if latest.get('cognition_candidate') or latest.get('maintenance_candidate'):
      r['auto_memory_ready']=True
     elif due:
      from auto_memory import settings_revision
      due['settings_revision']=settings_revision(owner,job['epoch'])
      latest['maintenance_due']=due;q.save_data(jid,latest);r['auto_memory_ready']=True
""")
    for path, source in files.items():
        compile(source, str(path), "exec")
    return files


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "cognition-stages-backup"
    release.main()
