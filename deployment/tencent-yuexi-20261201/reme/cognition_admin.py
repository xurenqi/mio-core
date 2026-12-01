"""Owner-issued edits for the existing live cognition layers."""

from contextlib import closing
import difflib
import hashlib
import json
import re
import time

import context_store
from cognition_context import L2, active_cognition
from cognition_prompts import prompt

ROLES = {"L0": "ds_l0", "L1": "ds_l1"}
LIMITS = {"L0": 2300, "L1": 1000, "L2": 1500}
VERSION = re.compile(r"[a-f0-9]{64}|missing")


def revision(value):
    return hashlib.sha256(value.encode()).hexdigest() if value is not None else "missing"


def connect():
    db = context_store.connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cognition_admin_history(
          id INTEGER PRIMARY KEY, owner TEXT NOT NULL, epoch INTEGER NOT NULL,
          layer TEXT NOT NULL, operation TEXT NOT NULL, reason TEXT NOT NULL,
          before_text TEXT, after_text TEXT, created REAL NOT NULL, outcome TEXT NOT NULL);
    """)
    return db


def override(owner, layer, db=None):
    if db is None:
        with closing(connect()) as connection:
            return override(owner, layer, connection)
    row = db.execute("""SELECT after_text FROM cognition_admin_history
                       WHERE owner=? AND layer=? AND outcome='done' ORDER BY id DESC LIMIT 1""",
                     (owner, layer)).fetchone()
    return row[0] if row else prompt(ROLES[layer])


def live(owner, root, layer, db):
    if layer in ROLES:
        return override(owner, layer, db)
    value = active_cognition(root)
    return value if (root / "workspace" / L2).is_file() else None


def dispatch(owner, epoch, root, request, expires, tool_call):
    if not isinstance(request, dict) or request.get("layer") not in LIMITS:
        raise ValueError("invalid layer")
    layer, action = request["layer"], request.get("action")
    shape = {"read": set(), "history": set(), "diff": {"entry_id"}, "replace": {"content"},
             "discard": set(), "rollback": {"entry_id"}, "restore": {"version"}}
    if action not in shape or (action in ("discard", "restore") and layer != "L2"):
        raise ValueError("invalid operation")
    read = action in ("read", "history", "diff")
    fields = {"layer", "action"} | shape[action] | (set() if read else {"expected_revision", "reason"})
    if set(request) != fields:
        raise ValueError("invalid fields")

    with closing(connect()) as db, db:
        if not read:
            db.execute("BEGIN IMMEDIATE")
        current = live(owner, root, layer, db)
        seen = revision(current)
        if action == "read":
            return {"state": "done", "layer": layer, "content": current, "revision": seen}
        if action == "history":
            rows = db.execute("""SELECT id,operation,reason,created,outcome FROM cognition_admin_history
                                 WHERE owner=? AND layer=? ORDER BY id DESC LIMIT 10""", (owner, layer))
            result = {"state": "done", "layer": layer, "revision": seen, "entries": [dict(r) for r in rows]}
            if layer == "L2":
                result["reme_history"] = tool_call(root, {"name": "memory_history", "args": {"path": L2}}, expires)
            return result
        if action in ("diff", "rollback"):
            entry = request["entry_id"]
            if type(entry) is not int or entry < 1:
                raise ValueError("invalid entry")
            row = db.execute("""SELECT before_text,after_text FROM cognition_admin_history
                                WHERE owner=? AND layer=? AND id=? AND outcome='done'""",
                             (owner, layer, entry)).fetchone()
            if row is None:
                raise ValueError("entry unavailable")
            if action == "diff":
                changes = difflib.unified_diff((row[0] or "").splitlines(), (row[1] or "").splitlines(),
                                               fromfile="before", tofile="after", lineterm="")
                return {"state": "done", "diff": "\n".join(changes)}
            value = row[0]
        else:
            value = request.get("content")
        guard = request["expected_revision"]
        reason = request["reason"]
        if not isinstance(guard, str) or not VERSION.fullmatch(guard):
            raise ValueError("invalid expected revision")
        if seen != guard:
            return {"state": "conflict", "revision": seen}
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200:
            raise ValueError("administrator reason required")
        if action == "replace" or value is not None:
            if not isinstance(value, str) or not value.strip() or len(value) > LIMITS[layer]:
                raise ValueError("invalid content")
        if time.time() >= expires:
            raise PermissionError("expired admin lease")
        if layer == "L2":
            args = {"path": L2, "expected_revision": guard}
            if action == "restore" or (action == "rollback" and current is None and value is not None):
                from memory_change_job import snapshot_content, snapshot_directory
                version = request.get("version")
                if action == "rollback":
                    archived_versions = sorted(snapshot_directory(root, L2).glob("*.json"))
                    version = next((file.stem for file in archived_versions
                                    if snapshot_content(root, dict(args, version=file.stem)) == value), None)
                if not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{32}", version):
                    raise ValueError("invalid restore version")
                archived = snapshot_content(root, dict(args, version=version))
                if not archived.strip() or len(archived) > LIMITS[layer]:
                    raise ValueError("restore exceeds L2 budget")
                args["version"] = version
                operation = "memory_restore"
            elif value is None:
                operation = "memory_trash"
            else:
                args["content"] = value
                operation = "memory_create" if guard == "missing" else "memory_update"
        audit = db.execute("""INSERT INTO cognition_admin_history
                            (owner,epoch,layer,operation,reason,before_text,after_text,created,outcome)
                            VALUES(?,?,?,?,?,?,?,?,?)""",
                           (owner, epoch, layer, action, reason, current, value, time.time(),
                            "done" if layer in ROLES else "pending")).lastrowid
        if layer in ROLES:
            return {"state": "done", "entry_id": audit, "source": "administrator",
                    "content": live(owner, root, layer, db), "revision": revision(value)}
        db.commit()

        response = tool_call(root, {"name": operation, "args": args}, expires)
        if response["isError"]:
            db.execute("UPDATE cognition_admin_history SET outcome='rejected' WHERE id=?", (audit,))
            return {"state": "rejected", "entry_id": audit}
        from auto_memory_job import receipt
        verified = receipt(response, L2)
        content = live(owner, root, layer, db)
        if verified["revision"] != revision(content):
            raise ValueError("administrator readback changed")
        db.execute("UPDATE cognition_admin_history SET outcome='done',after_text=? WHERE id=?", (content, audit))
        return {"state": "done", "entry_id": audit, "source": "administrator",
                "content": content, "revision": verified["revision"]}
