"""Owner-scoped durable limits for an authorized idle cognition task."""

from contextlib import closing
from datetime import datetime, timezone

import context_store

DEFAULTS = {"enabled": False, "interval_seconds": 3600, "ds_daily": 4,
            "qwen_daily": 2, "per_task": 2}
LIMITS = {"interval_seconds": (60, 604800), "ds_daily": (1, 500),
          "qwen_daily": (1, 500), "per_task": (1, 20)}


def connect():
    db = context_store.connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS idle_cognition_config(
            owner TEXT PRIMARY KEY, enabled INTEGER NOT NULL, interval_seconds INTEGER NOT NULL,
            ds_daily INTEGER NOT NULL, qwen_daily INTEGER NOT NULL, per_task INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS idle_cognition_consent(
            owner TEXT PRIMARY KEY, grant_epoch INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS idle_cognition_tasks(
            owner TEXT NOT NULL, task_id TEXT NOT NULL, grant_epoch INTEGER NOT NULL,
            started INTEGER NOT NULL, PRIMARY KEY(owner,task_id));
        CREATE TABLE IF NOT EXISTS idle_cognition_calls(
            owner TEXT NOT NULL, task_id TEXT NOT NULL, request_key TEXT NOT NULL,
            role TEXT NOT NULL, day_utc TEXT NOT NULL, PRIMARY KEY(owner,task_id,request_key));
    """)
    return db


def settings(owner, epoch, update=None):
    if update is not None and (
        not isinstance(update, dict) or set(update) != set(DEFAULTS)
        or type(update["enabled"]) is not bool
        or any(type(update[key]) is not int or not low <= update[key] <= high
               for key, (low, high) in LIMITS.items())
    ):
        raise ValueError("invalid idle cognition limits")
    with closing(connect()) as db, db:
        if update is not None:
            db.execute("INSERT OR REPLACE INTO idle_cognition_config VALUES (?,?,?,?,?,?)",
                       (owner, *(update[key] for key in DEFAULTS)))
            db.execute("INSERT OR REPLACE INTO idle_cognition_consent VALUES (?,?)", (owner, epoch))
        row = db.execute("""SELECT c.*, a.grant_epoch FROM idle_cognition_config c
                          LEFT JOIN idle_cognition_consent a ON a.owner=c.owner
                          WHERE c.owner=?""", (owner,)).fetchone()
        if not row:
            return dict(DEFAULTS)
        return {**{key: row[key] for key in LIMITS},
                "enabled": bool(row["enabled"] and row["grant_epoch"] == epoch)}


def configure(owner, *, enabled, interval_seconds, ds_daily, qwen_daily, per_task, epoch):
    return settings(owner, epoch, dict(enabled=enabled, interval_seconds=interval_seconds,
                                      ds_daily=ds_daily, qwen_daily=qwen_daily, per_task=per_task))


def active_config(db, owner, epoch):
    return db.execute("""SELECT c.* FROM idle_cognition_config c
                       JOIN idle_cognition_consent a ON a.owner=c.owner
                       WHERE c.owner=? AND a.grant_epoch=? AND c.enabled=1""",
                      (owner, epoch)).fetchone()


def start(owner, task_id, epoch, *, now, last_chat, chat_running):
    """The caller owns the existing signed grant and normal chat idle status."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        settings = active_config(db, owner, epoch)
        if not settings or not settings["enabled"] or chat_running:
            return False
        last = db.execute("SELECT MAX(started) FROM idle_cognition_tasks WHERE owner=?", (owner,)).fetchone()[0]
        if now - max(last or 0, last_chat or 0) < settings["interval_seconds"]:
            return False
        return db.execute("INSERT OR IGNORE INTO idle_cognition_tasks VALUES (?,?,?,?)",
                          (owner, task_id, epoch, now)).rowcount == 1


def reserve_call(owner, task_id, request_key, epoch, role, *, now):
    """Reserve a call once before dispatch. Ambiguous calls still count."""
    column = {"ds": "ds_daily", "qwen": "qwen_daily"}.get(role)
    if not column:
        raise ValueError("unknown idle model role")
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        settings = active_config(db, owner, epoch)
        task = db.execute("SELECT grant_epoch FROM idle_cognition_tasks WHERE owner=? AND task_id=?",
                          (owner, task_id)).fetchone()
        if not settings or not settings["enabled"] or not task or task["grant_epoch"] != epoch:
            return False
        task_calls = db.execute("SELECT COUNT(*) FROM idle_cognition_calls WHERE owner=? AND task_id=?",
                                (owner, task_id)).fetchone()[0]
        daily = db.execute(
            "SELECT COUNT(*) FROM idle_cognition_calls WHERE owner=? AND role=? AND day_utc=?",
            (owner, role, day),
        ).fetchone()[0]
        if task_calls >= settings["per_task"] or daily >= settings[column]:
            return False
        return db.execute("INSERT OR IGNORE INTO idle_cognition_calls VALUES (?,?,?,?,?)",
                          (owner, task_id, request_key, role, day)).rowcount == 1


QUESTION = "[YUEXI_IDLE_COGNITION_V1]"


def activity(queue, owner):
    chat_running = queue.one(
        """SELECT COUNT(*) n FROM jobs j JOIN task_data t ON j.id=t.job
           WHERE j.owner=? AND j.state IN ('queued','running')
           AND json_type(t.state_json,'$.chat')='object'""", owner,
    )["n"] > 0
    with closing(context_store.connect()) as db:
        last_chat = db.execute("SELECT MAX(created) FROM turns WHERE owner=?", (owner,)).fetchone()[0]
    return last_chat or 0, chat_running


def wake(queue, owner, envelope):
    from cognition_prompts import prompt

    if envelope["scope"] != "read" or envelope["question"] != QUESTION:
        raise PermissionError("invalid idle task")
    epoch = envelope["grant"]["epoch"]
    with queue.tx():
        queue.auth(owner, "read", epoch)
        old = queue.one("SELECT id FROM jobs WHERE owner=? AND request=?", owner, envelope["request_key"])
        if old and queue.one("SELECT job FROM task_data WHERE job=?", old["id"]):
            return queue.report(owner, old["id"])
        if not settings(owner, epoch)["enabled"]:
            return {"state": "disabled"}
        last, busy = activity(queue, owner)
        now = queue.clock()
        if now >= envelope["grant"]["expires"] or busy:
            return {"state": "disabled"}
        if queue.one("SELECT COUNT(*) n FROM jobs")["n"] >= 512:
            return {"state": "disabled"}
    # Start records admission once even if the transport loses the response.
    import uuid
    admission = uuid.uuid4().hex
    if not start(owner, admission, epoch, now=now, last_chat=last, chat_running=busy):
        return {"state": "disabled"}
    job = queue.submit(owner, envelope["request_key"], QUESTION, "read")
    with queue.tx():
        if not queue.one("SELECT job FROM task_data WHERE job=?", job):
            queue.save_data(job, {
                "kind": "model", "idle_cognition": admission, "mcp_tools": [],
                "messages": [
                    {"role": "system", "content": prompt("ds_l0") + "\n\n" + prompt("ds_l1")},
                    {"role": "user", "content": "空闲自主思考任务。选择一个方向作简短思考，也可以直接结束。请简短记录想法。"},
                ],
                "seen": [], "calls": [], "effects": [], "fetched": {},
            })
    return queue.report(owner, job)
