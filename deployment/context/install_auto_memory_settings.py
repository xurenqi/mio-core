"""Install the signed settings handler alongside an existing v41 bridge."""

import argparse
import shutil
from pathlib import Path

APP = Path("/opt/mio-yuexi/reme")
HERE = Path(__file__).resolve().parent


def patched_gateway(source):
    phase = "'cancel':{'task_id','request_key'},'invalidate':set()"
    dispatch = "  q.auth(owner,'read')\n"
    if source.count(phase) != 1 or source.count(dispatch) != 1:
        raise ValueError("unexpected gateway source")
    source = source.replace(phase, phase + ",'auto_memory_settings':{'settings'}", 1)
    return source.replace(dispatch, dispatch + '''  if phase=='auto_memory_settings':
   from auto_memory import authorization
   owner_root(owner)
   settings=e['settings']
   if settings is not None and (not isinstance(settings,dict) or set(settings)!= {'enabled','expected_revision'} or type(settings['enabled']) is not bool):
    raise Denied('automatic memory settings schema')
   with q.tx():
    q.auth(owner,'read',e['grant']['epoch'])
    if time.time()>=e['grant']['expires']:raise Denied('expired settings request')
    try:
     current=authorization(owner,e['grant']['epoch'],**(settings or {}))
    except PermissionError as error:
     raise Denied('automatic memory settings changed') from error
   return dict(state='done',settings=current)
''', 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    gateway = APP / "reme_gateway.py"
    source = patched_gateway(gateway.read_text())
    compile(source, str(gateway), "exec")
    for name in ("auto_memory.py", "auto_memory_candidate.py", "auto_memory_extraction.py"):
        compile((HERE / name).read_bytes(), name, "exec")
    if args.check:
        return
    # Run while the existing bridge is stopped, via the approved release job.
    backup = APP / "reme_gateway.before-auto-memory.py"
    with backup.open("xb") as stream:
        stream.write(gateway.read_bytes())
    for name in ("auto_memory.py", "auto_memory_candidate.py", "auto_memory_extraction.py"):
        shutil.copyfile(HERE / name, APP / name)
    staged = gateway.with_suffix(".new")
    staged.write_text(source)
    staged.chmod(gateway.stat().st_mode & 0o777)
    staged.replace(gateway)


if __name__ == "__main__":
    main()
