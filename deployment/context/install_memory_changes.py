"""Replace direct formal DS operations with the signed approval stages."""

from pathlib import Path

import install_memory_maintenance as release
from install_auto_memory import APP, once

HERE = Path(__file__).resolve().parent


def patches():
    legacy_l2 = APP / "l2_index.txt"
    if legacy_l2.exists() and legacy_l2.read_text().strip():
        raise ValueError("legacy L2 index needs guarded migration")
    gateway = (APP / "reme_gateway.py").read_text()
    anchor = "  if phase=='submit':\n"
    gateway = once(gateway, anchor, anchor + """   from memory_change_job import RESUME
   if e['question'].startswith(RESUME):
    from memory_change_job import submit_resume
    try:
     owner_root(owner)
     return submit_resume(q,owner,e)
    except PermissionError as error:
     raise Denied('formal change resumption refused') from error
""")
    worker = (APP / "reme_execution.py").read_text()
    anchor = "  if state['kind']=='maintenance_plan':\n"
    worker = once(worker, anchor, """  if state['kind'] in ('formal_change_review','formal_change_commit'):
   from memory_change_job import run
   run(q,owner,jid,attempt,permit,owner_root(owner),tools or tool_call);return
""" + anchor)
    anchor = "   pending=state['pending'];name=pending['name']\n"
    worker = once(worker, anchor, anchor + """   if name not in READ:
    if r['scope']!='write':raise PermissionError('read-only task')
    from memory_change_job import prepare
    prepare(q,owner,jid,attempt,permit,state,pending);return
""")
    anchor = "'auto_review','maintenance_plan'):"
    worker = once(worker, anchor, "'auto_review','maintenance_plan','formal_change_review'):")
    return {
        APP / "reme_gateway.py": gateway,
        APP / "reme_execution.py": worker,
        **{APP / name: (HERE / name).read_text() for name in (
            "memory_change_job.py", "memory_change_review.py", "memory_layers.py",
            "auto_memory_job.py", "context_store.py",
        )},
    }


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "memory-change-review-backup"
    release.main()
