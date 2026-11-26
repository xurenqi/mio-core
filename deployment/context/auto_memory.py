"""Persistent opt-in and exactly-once source claims for daily memory stages."""

import hashlib
import json
from contextlib import closing

import context_store


def connect():
    db = context_store.connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS auto_memory_settings (
            owner TEXT PRIMARY KEY, enabled INTEGER NOT NULL,
            grant_epoch INTEGER NOT NULL, revision INTEGER NOT NULL,
            watermark INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS auto_memory_claims (
            owner TEXT NOT NULL, turn_id INTEGER NOT NULL,
            source_sha TEXT NOT NULL, settings_revision INTEGER NOT NULL,
            PRIMARY KEY (owner, turn_id)
        );
        CREATE TABLE IF NOT EXISTS auto_memory_candidates (
            owner TEXT NOT NULL, turn_id INTEGER NOT NULL,
            source_sha TEXT NOT NULL, settings_revision INTEGER NOT NULL,
            evidence TEXT NOT NULL, status TEXT NOT NULL,
            PRIMARY KEY (owner, turn_id)
        );
    """)
    return db


def setting(db, owner):
    return db.execute(
        "SELECT * FROM auto_memory_settings WHERE owner=?", (owner,)
    ).fetchone()


def set_enabled(owner, grant_epoch, enabled, expected_revision):
    """Called by the trusted authorization handler with its current grant epoch."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = setting(db, owner)
        if current and grant_epoch < current["grant_epoch"]:
            raise PermissionError("stale authorization")
        if current and current["enabled"] == enabled and current["grant_epoch"] == grant_epoch:
            return dict(current)
        if (current["revision"] if current else 0) != expected_revision:
            raise PermissionError("automatic memory settings changed")
        watermark = db.execute(
            "SELECT COALESCE(MAX(id), 0) FROM turns WHERE owner=?", (owner,)
        ).fetchone()[0]
        revision = current["revision"] + 1 if current else 1
        db.execute(
            "INSERT OR REPLACE INTO auto_memory_settings VALUES (?, ?, ?, ?, ?)",
            (owner, enabled, grant_epoch, revision, watermark),
        )
        return dict(setting(db, owner))


def authorization(owner, grant_epoch, enabled=None, expected_revision=None):
    """Expose state without treating a grant renewal as an automatic opt-in."""
    if enabled is not None:
        if type(enabled) is not bool or type(expected_revision) is not int:
            raise ValueError("invalid automatic memory settings")
        current = set_enabled(owner, grant_epoch, enabled, expected_revision)
    else:
        with closing(connect()) as db:
            row = setting(db, owner)
            current = dict(row) if row else None
    return {
        "enabled": bool(current and current["enabled"] and current["grant_epoch"] == grant_epoch),
        "revision": current["revision"] if current else 0,
    }


def verified_sources(db, owner, conversation, generation, source_sha, watermark):
    summary = db.execute("""
        SELECT a.* FROM summaries a JOIN sessions s
          ON s.owner=a.owner AND s.conversation=a.conversation AND s.generation=a.generation
        WHERE a.owner=? AND a.conversation=? AND a.generation=?
        ORDER BY a.id DESC LIMIT 1
    """, (owner, conversation, generation)).fetchone()
    if not summary or summary["source_sha"] != source_sha or not summary["input_ids"]:
        return []

    input_ids = json.loads(summary["input_ids"])
    covered_ids = json.loads(summary["covered_ids"])
    if not input_ids or input_ids[:len(covered_ids)] != covered_ids:
        return []

    parent_sha = None
    if summary["parent"] is not None:
        parent = db.execute("""
            SELECT source_sha FROM summaries
            WHERE id=? AND owner=? AND conversation=? AND generation=?
        """, (summary["parent"], owner, conversation, generation)).fetchone()
        if not parent:
            return []
        parent_sha = parent["source_sha"]

    first = int(input_ids[0].split(":")[0])
    last = int(input_ids[-1].split(":")[0])
    rows = db.execute("""
        SELECT * FROM turns WHERE owner=? AND conversation=? AND generation=?
        AND id BETWEEN ? AND ? AND assistant IS NOT NULL ORDER BY id
    """, (owner, conversation, generation, first, last))
    messages = []
    sources = []
    covered = set(covered_ids)
    for row in rows:
        turn_id = row["id"]
        for role in ("user", "assistant"):
            messages.append({"id": f"{turn_id}:{role}", "role": role, "content": row[role]})
        if turn_id > watermark and both_messages_covered(turn_id, covered):
            sources.append({"id": turn_id, "text": row["user"]})

    if [message["id"] for message in messages] != input_ids:
        return []
    payload = {"messages": messages, "previous_summary": parent_sha}
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return sources if digest == source_sha else []


def both_messages_covered(turn_id, covered):
    return f"{turn_id}:user" in covered and f"{turn_id}:assistant" in covered


def claim_batch(owner, conversation, generation, source_sha, grant_epoch, settings_revision):
    """Claim bounded inputs before calling a candidate model. Claims are never replayed."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = setting(db, owner)
        if not current or not current["enabled"] or (
            current["grant_epoch"], current["revision"]
        ) != (grant_epoch, settings_revision):
            return []
        sources = verified_sources(
            db, owner, conversation, generation, source_sha, current["watermark"]
        )
        claimed = []
        size = 0
        for source in sources:
            length = len(source["text"].encode())
            if length > 12000 or size + length > 12000:
                continue
            inserted = db.execute(
                "INSERT OR IGNORE INTO auto_memory_claims VALUES (?, ?, ?, ?)",
                (owner, source["id"], source_sha, settings_revision),
            )
            if inserted.rowcount:
                claimed.append(source)
                size += length
            if len(claimed) == 12:
                break
        return claimed


def settings_revision(owner, grant_epoch):
    with closing(connect()) as db:
        current = setting(db, owner)
        if current and current["enabled"] and current["grant_epoch"] == grant_epoch:
            return current["revision"]
    return None


def save_candidate(owner, conversation, generation, source_sha, grant_epoch, revision, candidate):
    """Retain a validated candidate only while its source and opt-in still match."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = setting(db, owner)
        if not current or not current["enabled"] or (
            current["grant_epoch"], current["revision"]
        ) != (grant_epoch, revision):
            return False
        claimed = db.execute("""
            SELECT 1 FROM auto_memory_claims WHERE owner=? AND turn_id=?
            AND source_sha=? AND settings_revision=?
        """, (owner, candidate["source_id"], source_sha, revision)).fetchone()
        sources = verified_sources(
            db, owner, conversation, generation, source_sha, current["watermark"]
        )
        if not claimed or not any(
            source["id"] == candidate["source_id"] and source["text"] == candidate["evidence"]
            for source in sources
        ):
            return False
        result = db.execute("""
            INSERT OR IGNORE INTO auto_memory_candidates
            (owner, turn_id, source_sha, settings_revision, evidence, status)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (owner, candidate["source_id"], source_sha, revision,
              candidate["evidence"], candidate["status"]))
        return bool(result.rowcount)
