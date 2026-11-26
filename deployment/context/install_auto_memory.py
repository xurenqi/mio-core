"""Install the automatic memory delta on the v41 signed gateway and model service."""

import argparse
import ast
import copy
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from install_auto_memory_settings import patched_gateway

APP = Path("/opt/mio-yuexi/reme")
CORE = Path("/home/ubuntu/.local/share/yuexi-core-settings/server.py")
BACKUP = Path("/opt/mio-yuexi/auto-memory-v41-backup")
HERE = Path(__file__).resolve().parent
MODULES = (
    "auto_memory.py", "auto_memory_candidate.py",
    "auto_memory_extraction.py", "auto_memory_job.py",
)
CANDIDATE = "[YUEXI_AUTO_MEMORY_CANDIDATE_V1]\n"
REVIEW = "[YUEXI_AUTO_MEMORY_REVIEW_V1]\n"
SUMMARY = "[YUEXI_CONTEXT_SUMMARY_V1]\n"


def once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError("v41 source does not match expected anchor: " + anchor)
    return source.replace(anchor, replacement, 1)


def model_hook(source, prefix, module, function):
    anchor = f"        if args['prompt'].startswith({SUMMARY!r}):\n"
    matches = [
        node for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "_context_summary"
    ]
    if len(matches) != 1:
        raise ValueError("cannot identify v41 provider invocation")
    call = copy.deepcopy(matches[0])
    call.func.id = "_automatic_memory"
    call.args[2] = ast.parse(f"args['prompt'][{len(prefix)}:]", mode="eval").body
    hook = (
        f"        if args['prompt'].startswith({prefix!r}):\n"
        "            from pathlib import Path\n"
        "            if Path('/opt/mio-yuexi/reme/enabled').read_text().strip()!='formal-write':\n"
        "                raise ValueError('automatic memory disabled')\n"
        f"            from {module} import {function} as _automatic_memory\n"
        f"            return {ast.unparse(call)}\n"
    )
    return once(source, anchor, hook + anchor)


def patches():
    gateway = patched_gateway((APP / "reme_gateway.py").read_text())
    dispatch = "  if phase=='submit':\n"
    gateway = once(gateway, dispatch, dispatch + """   from auto_memory_job import JOB_PREFIX, submit
   if e['question'].startswith(JOB_PREFIX):
    try:
     return submit(q,owner,e)
    except PermissionError as error:
     raise Denied('automatic memory refused') from error
""")
    context = (APP / "context_runtime.py").read_text()
    line = "  state['context']['source_sha']=provenance\n"
    context = once(context, line, line + """  from auto_memory_extraction import schedule
  try:schedule(state,owner,r['epoch'],chat['conversation'],s['generation'],provenance)
  except Exception:pass
""")
    chat = (APP / "chat_adapter.py").read_text()
    line = " r=q.report(owner,jid);s=q.data(jid);chat=s.get('chat')\n"
    chat = once(chat, line, line + """ if chat and r['state']=='done' and s.get('auto_memory'):r['auto_memory_ready']=True
""")
    execution = (APP / "reme_execution.py").read_text()
    line = "  if state['kind']=='context':\n"
    execution = once(execution, line, r"""  if state['kind'].startswith('auto_'):
   from auto_memory_job import run
   def auto_model(prefix,payload):
    result=agent.core_call('tools/call',{'name':'yuexi_analyze','arguments':{'prompt':prefix+json.dumps(payload,ensure_ascii=False)}},core_token)
    output=json.loads('\n'.join(p['text'] for p in result.get('content',[]) if p.get('type')=='text'))
    credential=core_token.decode() if isinstance(core_token,bytes) else core_token
    if credential and credential in json.dumps(output,ensure_ascii=False):raise ValueError('credential echo')
    return output
   run(q,owner,jid,attempt,permit,owner_root(owner),auto_model,tools or tool_call);return
""" + line)
    execution = once(execution, " in ('model','context'):", " in ('model','context','auto_extract','auto_review'):")
    core = CORE.read_text()
    core = once(core, f"{SUMMARY!r})):fields=", f"{SUMMARY!r},{CANDIDATE!r},{REVIEW!r})):fields=")
    core = model_hook(core, CANDIDATE, "auto_memory_extraction", "core_candidate")
    core = model_hook(core, REVIEW, "auto_memory_job", "core_review")
    return {
        APP / "reme_gateway.py": gateway,
        APP / "context_runtime.py": context,
        APP / "chat_adapter.py": chat,
        APP / "reme_execution.py": execution,
        CORE: core,
        **{APP / name: (HERE / name).read_text() for name in MODULES},
    }


def put(path, data):
    old = path.stat() if path.exists() else None
    fd, filename = tempfile.mkstemp(dir=path.parent)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        temporary.chmod(old.st_mode & 0o777 if old else 0o644)
        if old:
            os.chown(temporary, old.st_uid, old.st_gid)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def service(action, *units):
    subprocess.run(["systemctl", action, *units], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    if (APP / "enabled").read_text().strip() != "formal-write":
        raise ValueError("expected v41 formal-write mode")
    files = patches()
    for path, source in files.items():
        compile(source, str(path), "exec")
    if opts.check:
        print("Automatic memory v41 patches compile")
        return

    if os.geteuid() != 0:
        raise PermissionError("approved root installation required")
    BACKUP.mkdir(mode=0o700)
    previous = {path: path.read_bytes() if path.exists() else None for path in files}
    for path, data in previous.items():
        if data is not None:
            shutil.copy2(path, BACKUP / path.name)
    bridge = ("mio-yuexi.socket", "mio-yuexi.service")
    try:
        service("stop", *bridge)
        for path, source in files.items():
            put(path, source.encode())
        service("restart", "yuexi-core.service")
        service("start", *bridge)
        service("is-active", "mio-yuexi.service", "yuexi-core.service")
    except BaseException:
        for path, data in previous.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                put(path, data)
        service("restart", "yuexi-core.service")
        service("start", *bridge)
        raise
    print("Automatic memory installed. The owner opt-in starts off.")


if __name__ == "__main__":
    main()
