"""Attach the GLM-only planner to the existing signed queue."""

import argparse
from pathlib import Path

from install_auto_memory import APP, once, put, service

HERE = Path(__file__).resolve().parent
BACKUP = APP.parent / "memory-maintenance-backup"
MODULES = ("context_model.py", "memory_maintenance_plan.py", "memory_maintenance_job.py")


def patches():
    gateway = (APP / "reme_gateway.py").read_text()
    needle = "  if phase=='submit':\n"
    gateway = once(gateway, needle, needle + """   from memory_maintenance_job import QUESTION as MAINTENANCE_QUESTION
   if e['question']==MAINTENANCE_QUESTION:
    from memory_maintenance_job import submit as submit_maintenance
    try:
     owner_root(owner)
     return submit_maintenance(q,owner,e)
    except PermissionError as error:
     raise Denied('maintenance task refused') from error
""")
    execution = (APP / "reme_execution.py").read_text()
    needle = "  if state['kind'].startswith('auto_'):\n"
    execution = once(execution, needle, """  if state['kind']=='maintenance_plan':
   from memory_maintenance_job import run
   run(q,owner,jid,attempt,permit,owner_root(owner));return
""" + needle)
    needle = "'auto_extract','auto_review'):"
    execution = once(execution, needle, "'auto_extract','auto_review','maintenance_plan'):")
    return {
        APP / "reme_gateway.py": gateway,
        APP / "reme_execution.py": execution,
        **{APP / name: (HERE / name).read_text() for name in MODULES},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    files = patches()
    for path, source in files.items():
        if path.suffix == ".py":
            compile(source, str(path), "exec")
    if opts.check:
        print("GLM planning patches compile against installed sources")
        return
    BACKUP.mkdir(mode=0o700)
    originals = {path: path.read_bytes() if path.exists() else None for path in files}
    for path, data in originals.items():
        if data is not None:
            (BACKUP / path.name).write_bytes(data)
    units = ("mio-yuexi.socket", "mio-yuexi.service")
    try:
        service("stop", *units)
        for path, source in files.items():
            put(path, source.encode())
        service("start", *units)
        service("is-active", "mio-yuexi.service", "yuexi-core.service")
    except BaseException:
        for path, data in originals.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                put(path, data)
        service("start", *units)
        raise


if __name__ == "__main__":
    main()
