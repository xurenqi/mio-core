"""Layer reads and maintenance admission on the existing Yuexi bridge."""

import json
import re
from contextlib import closing
from pathlib import Path

import context_store
import memory_maintenance_store
from context_adapter import Instructions
from context_model import count_text, public_settings
from memory_layer_config import layer_settings
from memory_layer_policy import L2_CHARACTER_LIMIT, episodic_tokens

APP = Path("/opt/mio-yuexi/reme")
RESPONSE_BYTES = 10000


def operator_instructions(directory=APP):
    return Instructions(
        (directory / "core_instructions.txt").read_text(encoding="utf-8"),
        (directory / "identity.txt").read_text(encoding="utf-8"),
    )


def measure_episodic(root):
    from auto_memory_job import corpus

    documents = corpus(root)
    if documents is None:
        return None
    return episodic_tokens(documents, count_text)


def after_chat(q, owner, job, request_key, root):
    """Account for an observed successful chat under its existing grant epoch."""
    from auto_memory import settings_revision

    with q.tx():
        q.auth(owner, "read", job["epoch"])
        if settings_revision(owner, job["epoch"]) is None:
            return
        tokens = measure_episodic(root)
        if tokens is not None:
            configured = public_settings()["glm_enabled"]
            memory_maintenance_store.claim(
                owner, request_key, job["epoch"], tokens,
                status="pending" if configured else "waiting_glm",
            )


def read_layer(owner, root, args):
    if not isinstance(args, dict) or type(args.get("layer")) is not str:
        raise ValueError("invalid memory layer request")
    layer = args["layer"]
    if layer in ("L0", "L1", "L2", "L3.2") and set(args) == {"layer"}:
        if layer in ("L0", "L1"):
            instructions = operator_instructions()
            return {"text": instructions.core if layer == "L0" else instructions.identity}
        if layer == "L2":
            from memory_change_job import L2_PATH
            file = root / "workspace" / L2_PATH
            try:
                with file.open(encoding="utf-8") as stream:
                    content = stream.read(L2_CHARACTER_LIMIT + 1)
            except FileNotFoundError:
                content = ""
            if len(content) > L2_CHARACTER_LIMIT:
                raise ValueError("L2 exceeds character budget")
            return {"text": content}
        with closing(context_store.connect()) as db:
            counts = dict(db.execute(
                """SELECT status,COUNT(*) FROM maintenance_checks
                WHERE owner=? AND status IN ('pending','waiting_glm') GROUP BY status""",
                (owner,),
            ))
        return {"tokens": measure_episodic(root),
                "hard_limit": layer_settings().l3_2_hard_limit, "maintenance": counts}

    if layer not in ("L3.1", "L4") or set(args) != {"layer", "conversation", "before"}:
        raise ValueError("invalid memory layer fields")
    conversation = args["conversation"]
    if not isinstance(conversation, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", conversation):
        raise ValueError("invalid conversation")
    if layer == "L3.1":
        if args["before"] is not None:
            raise ValueError("invalid recent context cursor")
        with closing(context_store.connect()) as db, db:
            db.execute("BEGIN")
            session = db.execute(
                "SELECT generation FROM sessions WHERE owner=? AND conversation=?",
                (owner, conversation),
            ).fetchone()
            if not session:
                return {"generation": None, "summary": None, "turns": []}
            generation = session["generation"]
            summary = db.execute(
                """SELECT text FROM summaries WHERE owner=? AND conversation=? AND generation=?
                ORDER BY id DESC LIMIT 1""",
                (owner, conversation, generation),
            ).fetchone()
            rows = list(db.execute(
                """SELECT id,user,assistant FROM turns
                WHERE owner=? AND conversation=? AND generation=? AND assistant IS NOT NULL
                ORDER BY id DESC LIMIT ?""",
                (owner, conversation, generation, layer_settings().recent_turns),
            ))
            return {"generation": generation, "summary": summary["text"] if summary else None,
                    "turns": [dict(row) for row in reversed(rows)]}
    return context_store.archive_turns(owner, conversation, before=args["before"], count_text=count_text)


def layer_response(owner, root, args):
    result = read_layer(owner, root, args)
    if len(json.dumps(result, ensure_ascii=False).encode()) > RESPONSE_BYTES:
        if args["layer"] != "L4" or not result["turns"]:
            return {"state": "too_large"}
        # Keep the cursor immediately before the oldest returned whole turn.
        while result["turns"] and len(json.dumps(result, ensure_ascii=False).encode()) > RESPONSE_BYTES:
            last = result["turns"].pop()
            result["tokens"] -= count_text(last["user"]) + count_text(last["assistant"]) + 12
            result["next_before"] = result["turns"][-1]["id"] if result["turns"] else last["id"]
        result["oversized"] = not result["turns"]
    return {"state": "done", "layer": args["layer"], "data": result}
