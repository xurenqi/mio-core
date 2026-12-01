"""Persistent, owner-scoped maintenance checks keyed to completed chat turns."""

from contextlib import closing

import context_store
from memory_layer_config import layer_settings
from memory_layer_policy import MaintenanceCursor, maintenance_threshold


def claim(owner, request_key, grant_epoch, tokens, *, status="claimed", explicit=False):
    """Called from the signed scheduler after measuring the live L3.2 corpus."""
    if status not in ("claimed", "pending", "waiting_glm"):
        raise ValueError("invalid maintenance admission state")
    if type(grant_epoch) is not int or grant_epoch < 1:
        raise ValueError("invalid maintenance grant epoch")
    settings = layer_settings()
    with closing(context_store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT id FROM turns WHERE owner=? AND request_key=? AND assistant IS NOT NULL",
            (owner, request_key),
        ).fetchone()
        if not row:
            return None

        # Counting only immutable completed turn rows makes chat retries and
        # conversation clearing independent of cooldowns. Use the live count
        # so concurrently finished turns remain monotonic when claims arrive out of order.
        completed = db.execute(
            "SELECT COUNT(*) FROM turns WHERE owner=? AND assistant IS NOT NULL",
            (owner,),
        ).fetchone()[0]
        existing = db.execute(
            """SELECT tier, completed_turns, grant_epoch, status FROM maintenance_checks
               WHERE owner=? AND turn_id=?""",
            (owner, row["id"]),
        ).fetchone()
        if existing:
            if explicit and existing["grant_epoch"] == grant_epoch and existing["status"] in ("pending", "waiting_glm"):
                return {"turn_id": row["id"], "completed_turns": existing["completed_turns"],
                        "tier": existing["tier"]}
            return None
        previous = dict(db.execute(
            """SELECT tier, MAX(completed_turns) FROM maintenance_checks
            WHERE owner=? AND tier IN (2000,3000) GROUP BY tier""",
            (owner,),
        ))
        tier = maintenance_threshold(
            tokens, completed, MaintenanceCursor(previous.get(2000, 0), previous.get(3000, 0)),
            settings,
        )
        db.execute(
            """INSERT INTO maintenance_checks
            (owner,turn_id,completed_turns,grant_epoch,tier,status)
            VALUES (?,?,?,?,?,?)""",
            (owner, row["id"], completed, grant_epoch, tier, status if tier or explicit else "not_due"),
        )
        return {"turn_id": row["id"], "completed_turns": completed, "tier": tier} if tier or explicit else None


def finish(owner, turn_id, grant_epoch, outcome):
    if outcome not in ("kept", "changed", "uncertain", "cancelled"):
        raise ValueError("unknown maintenance outcome")
    with closing(context_store.connect()) as db, db:
        result = db.execute(
            """UPDATE maintenance_checks SET status=?
            WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='claimed'""",
            (outcome, owner, turn_id, grant_epoch),
        )
        return bool(result.rowcount)
