"""Install owner-only cognition administration on the signed gateway."""

from pathlib import Path

from install_auto_memory import APP, once
import install_memory_maintenance as release

HERE = Path(__file__).resolve().parent


def patches():
    gateway = APP / "reme_gateway.py"
    phase = "'idle_cognition_settings':{'settings'}"
    source = once(gateway.read_text(), phase, phase + ",'cognition_admin':{'admin_request'}")
    anchor = "  if phase=='idle_cognition_settings':\n"
    source = once(source, anchor, """  if phase=='cognition_admin':
   from cognition_admin import dispatch
   from reme_execution import tool_call
   epoch=e['grant']['epoch']
   with q.tx():
    if not isinstance(e['admin_request'],dict):raise Denied('invalid admin request')
    action=e['admin_request'].get('action')
    q.auth(owner,'read' if action in ('read','history','diff') else 'write',epoch)
    if time.time()>=e['grant']['expires']:raise Denied('expired administrator request')
    return dispatch(owner,epoch,owner_root(owner),e['admin_request'],e['grant']['expires'],tool_call)
""" + anchor)
    files = {gateway: source, APP / "cognition_admin.py": (HERE / "cognition_admin.py").read_text()}
    context = APP / "cognition_context.py"
    files[context] = once(context.read_text(), '    output = [{"role": "system", "content": prompt("ds_l0") + "\\n\\n[L1]\\n" + prompt("ds_l1")',
        '    from cognition_admin import override\n    output = [{"role": "system", "content": override(owner, "L0") + "\\n\\n[L1]\\n" + override(owner, "L1")')
    idle = APP / "cognition_idle_budget.py"
    files[idle] = once(idle.read_text(), '    from cognition_prompts import prompt\n',
                      '    from cognition_admin import override\n')
    files[idle] = once(files[idle], 'prompt("ds_l0") + "\\n\\n" + prompt("ds_l1")',
                      'override(owner, "L0") + "\\n\\n" + override(owner, "L1")')
    return files


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "cognition-admin-backup"
    release.main()
