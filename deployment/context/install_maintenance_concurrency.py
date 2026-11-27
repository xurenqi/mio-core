"""Keep scheduled organization out of the foreground model slot."""

from install_auto_memory import APP, once
import install_memory_maintenance as release


def patches():
    path = APP / "reme_execution.py"
    source = once(path.read_text(), "IDLE_LIMIT=threading.BoundedSemaphore(1)",
                  "BACKGROUND_LIMIT=threading.BoundedSemaphore(1)")
    source = once(source, """ idle=bool(q.data(e['task_id']).get('idle_cognition'))
 worker_limit=IDLE_LIMIT if idle else LIMIT""", """ data=q.data(e['task_id'])
 background=bool(data.get('idle_cognition')) or data['kind']=='maintenance_plan'
 worker_limit=BACKGROUND_LIMIT if background else LIMIT""")
    source = once(source, "if not idle and q.data(e['task_id'])['kind'] in ",
                  "if not background and data['kind'] in ")
    return {path: source}


if __name__ == "__main__":
    release.patches = patches
    release.BACKUP = APP.parent / "maintenance-concurrency-backup"
    release.main()
