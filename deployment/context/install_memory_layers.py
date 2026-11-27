"""Install layered reads and durable maintenance admission on the existing services."""

import argparse
from pathlib import Path

from install_auto_memory import APP, once, put, service

HERE = Path(__file__).resolve().parent
BACKUP = APP.parent / "layered-memory-backup"
MODULES = (
    "memory_layers.py", "memory_layer_config.py", "memory_layer_policy.py",
    "memory_maintenance_store.py", "context_adapter.py", "context_store.py", "auto_memory_job.py",
)


def patches():
    gateway = (APP / "reme_gateway.py").read_text()
    marker = "'auto_memory_settings':{'settings'}"
    gateway = once(gateway, marker, marker + ",'memory_layer_read':{'layer_request'}")
    marker = "  if phase=='auto_memory_settings':\n"
    gateway = once(gateway, marker, """  if phase=='memory_layer_read':
   from memory_layers import layer_response
   with q.tx():
    q.auth(owner,'read',e['grant']['epoch'])
    if time.time()>=e['grant']['expires']:raise Denied('expired layer read')
    result=layer_response(owner,owner_root(owner),e['layer_request'])
    if time.time()>=e['grant']['expires']:raise Denied('expired layer read')
    return result
""" + marker)

    chat = (APP / "chat_adapter.py").read_text()
    marker = "  if status=='done' and row and row['message'] is not None:store.append(owner,chat['conversation'],chat['request_key'],row['message'],r['answer'])\n"
    chat = once(chat, marker, marker + """  if status=='done' and row and row['message'] is not None:
   from sqlite3 import Error as StorageError
   from queue_guard import Denied
   from memory_layers import after_chat
   from reme_runtime import owner_root
   try:after_chat(q,owner,q.job(owner,jid),chat['request_key'],owner_root(owner))
   except (Denied,StorageError,PermissionError,ValueError,OSError):pass
""")

    runtime = (APP / "context_runtime.py").read_text()
    marker = "from context_model import SummaryModel,count_text,settings,provider"
    runtime = once(runtime, marker, marker + """
from memory_layer_config import layer_settings
from memory_layer_policy import protected_turn_start
""".rstrip())
    marker = "'budget':budget(current)}"
    runtime = once(runtime, marker, "'budget':budget(current),'recent_turns':layer_settings().recent_turns}")
    marker = "if rows and history_size(rows,summary)>="
    runtime = once(runtime, marker, "if rows and protected_turn_start(rows,state['context']['recent_turns']) and history_size(rows,summary)>=")
    runtime = once(runtime, "timeout=9))", "timeout=9,recent_turns=state['context'].get('recent_turns',5)))")
    marker = "  if result.status!='compacted':"
    build = "build(rows,a['text'] if a else '',chat['message'],chat.get('write_allowed',False))"
    runtime = once(runtime, marker, f"""  if result.status=='unchanged':
   state['messages']={build};state['kind']='model'
   q.save_data(jid,state)
   q.db.execute("UPDATE jobs SET state='queued',step=step+1,attempt=NULL WHERE id=?",(jid,))
   return
""" + marker)
    return {
        APP / "reme_gateway.py": gateway,
        APP / "chat_adapter.py": chat,
        APP / "context_runtime.py": runtime,
        **{APP / name: (HERE / name).read_text() for name in MODULES},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = patches()
    for path, source in files.items():
        compile(source, str(path), "exec")
    if args.check:
        print("Layered memory patches compile against installed sources")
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
