"""Expose owner-scoped idle cognition preferences through the signed gateway."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    gateway = APP / "reme_gateway.py"
    phase = "'auto_memory_settings':{'settings'}"
    source = once(gateway.read_text(), phase, phase + ",'idle_cognition_settings':{'settings'}")
    anchor = "  if phase=='auto_memory_settings':\n"
    source = once(source, anchor, """  if phase=='idle_cognition_settings':
   from cognition_idle_budget import settings as idle_settings
   epoch=e['grant']['epoch']
   with q.tx():
    q.auth(owner,'read',epoch)
    if time.time()>=e['grant']['expires']:raise Denied('expired idle settings request')
    current=idle_settings(owner,epoch,e['settings'])
   return dict(state='done',settings=current)
""" + anchor)
    return {gateway: source, APP / "cognition_idle_budget.py": (HERE / "cognition_idle_budget.py").read_text()}


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "idle-cognition-settings-backup"
    release.main()
