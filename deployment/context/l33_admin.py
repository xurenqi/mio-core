"""Owner-admin editing for the current handoff using native note revisions."""
from contextlib import closing
import time
import uuid

import context_store
from cognition_admin import revision


def dispatch(owner, epoch, request, expires):
    action = request["action"]
    fields = {
        "read": set(),
        "history": set(),
        "replace": {"content", "expected_revision", "reason"},
        "discard": {"expected_revision", "reason"},
        "rollback": {"entry_id", "expected_revision", "reason"},
    }
    if action not in fields or set(request) != fields[action] | {"layer", "action"}:
        raise ValueError("invalid note admin request")
    with closing(context_store.connect()) as db, db:
        db.execute("BEGIN" if action in ("read", "history") else "BEGIN IMMEDIATE")
        if time.time() >= expires:
            raise PermissionError("expired administrator request")
        current = context_store.l33_read(db, owner)
        content = current["content"] or None
        seen = revision(str(current["revision"]))
        result = {"state": "done", "layer": "L3.3", "revision": seen}
        if action == "read":
            return {**result, "content": content}
        if action == "history":
            entries = db.execute(
                "SELECT id, archived AS created FROM l33_archive WHERE owner=? ORDER BY id DESC LIMIT 20",
                (owner,),
            )
            return {**result, "entries": [dict(row) for row in entries]}

        reason = request["reason"]
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 200:
            raise ValueError("invalid reason")
        if request["expected_revision"] != seen:
            return {"state": "conflict", "revision": seen}
        if action == "replace":
            value = request["content"]
            if not isinstance(value, str) or not value.strip() or "\0" in value:
                raise ValueError("invalid note content")
        elif action == "discard":
            value = ""
        else:
            entry = request["entry_id"]
            if type(entry) is not int or entry < 1:
                raise ValueError("invalid note version")
            row = db.execute("SELECT content FROM l33_archive WHERE owner=? AND id=?", (owner, entry)).fetchone()
            if row is None:
                raise ValueError("note version unavailable")
            value = row["content"]

        if time.time() >= expires:
            raise PermissionError("expired administrator request")
        receipt = context_store.l33_replace(db, owner, value, current["revision"], "admin:" + uuid.uuid4().hex)
        db.execute("""CREATE TABLE IF NOT EXISTS l33_admin_audit(
            owner TEXT NOT NULL, epoch INTEGER NOT NULL, operation TEXT NOT NULL,
            reason TEXT NOT NULL, before_revision INTEGER NOT NULL, after_revision INTEGER NOT NULL,
            archived_id INTEGER, created REAL NOT NULL)""")
        db.execute(
            "INSERT INTO l33_admin_audit VALUES (?,?,?,?,?,?,?,?)",
            (owner, epoch, action, reason.strip(), current["revision"], receipt["revision"],
             receipt["archived_id"], time.time()),
        )
        return {**result, "revision": revision(str(receipt["revision"])), "changed": receipt["changed"]}
