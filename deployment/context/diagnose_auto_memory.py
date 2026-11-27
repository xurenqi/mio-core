"""Add bounded production diagnostics to the two automatic-memory model stages."""

import argparse
import ast
from pathlib import Path
import shutil

from install_auto_memory import APP, BACKUP, CORE, put, service

DIAGNOSTIC_BACKUP = BACKUP.with_name("auto-memory-diagnostic-backup")
REASONS = (
    "provider_http", "provider_timeout", "provider_transport",
    "invalid_model_output", "provider_response_shape",
)


def patch_core(source):
    tree = ast.parse(source)
    calls = sorted(
        (n for n in ast.walk(tree) if isinstance(n, ast.Return)
         and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
         and n.value.func.id == "_automatic_memory"),
        key=lambda n: n.lineno,
        reverse=True,
    )
    if len(calls) != 2:
        raise ValueError("expected the installed v43 automatic memory dispatch")
    lines = source.splitlines(keepends=True)
    for node in calls:
        lines[node.lineno - 1:node.end_lineno] = [
            "            from urllib.error import HTTPError, URLError\n",
            "            try:\n",
            f"                return {ast.unparse(node.value)}\n",
            "            except HTTPError:\n",
            "                return {'auto_model_error':'provider_http'}\n",
            "            except TimeoutError:\n",
            "                return {'auto_model_error':'provider_timeout'}\n",
            "            except (URLError,OSError):\n",
            "                return {'auto_model_error':'provider_transport'}\n",
            "            except ValueError:\n",
            "                return {'auto_model_error':'invalid_model_output'}\n",
            "            except (KeyError,IndexError,TypeError):\n",
            "                return {'auto_model_error':'provider_response_shape'}\n",
        ]
    return "".join(lines)


def patch_execution(source):
    tree = ast.parse(source)
    model = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "auto_model")
    body_start = model.body[0].lineno - 1
    lines = source.splitlines(keepends=True)
    body = lines[body_start:model.end_lineno]
    replacement = [
        "    started=time.monotonic()\n",
        "    outcome='bridge_refusal'\n",
        "    try:\n",
        *[" " + line for line in body[:-1]],
        f"     reason=output.get('auto_model_error') if isinstance(output,dict) else None\n",
        f"     if reason in {REASONS!r}:\n",
        "      outcome=reason\n",
        "      raise ValueError('automatic memory model failed')\n",
        "     outcome='response_received'\n",
        "     return output\n",
        "    finally:\n",
        "     with q.tx():\n",
        "      current=q.job(owner,jid)\n",
        "      if current['state']=='running' and current['attempt']==attempt:\n",
        "       data=q.data(jid)\n",
        "       data.setdefault('auto_model_diagnostics',[]).append({'stage':data['kind'],'outcome':outcome,'elapsed_ms':round((time.monotonic()-started)*1000)})\n",
        "       q.save_data(jid,data)\n",
    ]
    lines[body_start:model.end_lineno] = replacement
    return "".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    execution = APP / "reme_execution.py"
    originals = {CORE: CORE.read_bytes(), execution: execution.read_bytes()}
    updated = {
        CORE: patch_core(originals[CORE].decode()),
        execution: patch_execution(originals[execution].decode()),
    }
    for path, source in updated.items():
        compile(source, str(path), "exec")
    if opts.check:
        print("Automatic memory diagnostics compile")
        return
    DIAGNOSTIC_BACKUP.mkdir(mode=0o700)
    for path in originals:
        shutil.copy2(path, DIAGNOSTIC_BACKUP / path.name)
    bridge = ("mio-yuexi.socket", "mio-yuexi.service")
    try:
        service("stop", *bridge)
        for path, source in updated.items():
            put(path, source.encode())
        service("restart", "yuexi-core.service")
        service("start", *bridge)
        service("is-active", "mio-yuexi.service", "yuexi-core.service")
    except BaseException:
        for path, data in originals.items():
            put(path, data)
        service("restart", "yuexi-core.service")
        service("start", *bridge)
        raise


if __name__ == "__main__":
    main()
