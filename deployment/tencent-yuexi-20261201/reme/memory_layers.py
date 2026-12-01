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
    from cognition_prompts import prompt
    return Instructions(prompt("ds_l0"), prompt("ds_l1"))


def measure_episodic(root):
    from l32_transfer import episodic_documents
    return sum(count_text(text) for _,text in episodic_documents(root))



def measure_for_chat(owner, request_key, root, epoch):
    """Count the eligible raw turns with L3.2; exclude the five protected turns."""
    with closing(context_store.readonly()) as db:
        row=db.execute("SELECT conversation FROM turns WHERE owner=? AND request_key=? AND assistant IS NOT NULL",
                       (owner,request_key)).fetchone()
    if not row:
        raise ValueError("missing completed chat for measurement")
    snapshot=context_store.l31_active_snapshot(owner,row["conversation"],epoch=epoch)
    return context_store.l31_batch_measure(snapshot,measure_episodic(root),count_text)


def after_chat(q, owner, job, request_key, root, *, requested_revision=None):
    """Account for an observed successful chat under its existing grant epoch."""
    from auto_memory import settings_revision

    with q.tx():
        q.auth(owner, "read", job["epoch"])
        revision = settings_revision(owner, job["epoch"])
        if revision is None:
            return
        explicit = requested_revision is not None and requested_revision == revision
        tokens = measure_for_chat(owner, request_key, root, job["epoch"])
        if explicit or tokens is not None:
            from model_roles import available
            configured = available("compression")
            check = memory_maintenance_store.claim(
                owner, request_key, job["epoch"], tokens,
                status="pending" if configured else "waiting_glm", explicit=explicit,
            )
            return check if configured else None


def read_layer(owner, root, args, *, grant_epoch=None):
    if not isinstance(args, dict) or type(args.get("layer")) is not str:
        raise ValueError("invalid memory layer request")
    layer = args["layer"]
    if layer=="L3.3" and set(args)=={"layer"}:
        with closing(context_store.readonly()) as db:
            note=context_store.l33_read(db,owner)
        from system_clock import stamp
        return {"content":note["content"],"revision":note["revision"],
                "created_utc":stamp(note["created"]) if note["created"] is not None else None,
                "updated_utc":stamp(note["updated"]) if note["updated"] is not None else None,
                "user_editable":False}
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
                WHERE owner=? AND grant_epoch=? AND status IN ('pending','waiting_glm','partial') GROUP BY status""",
                (owner, grant_epoch),
            ))
        return {"tokens": measure_episodic(root),
                "hard_limit": layer_settings().l3_2_hard_limit, "hard_limit_enforced": False, "maintenance": counts}

    if layer not in ("L3.1", "L4") or set(args) != {"layer", "conversation", "before"}:
        raise ValueError("invalid memory layer fields")
    conversation = args["conversation"]
    if not isinstance(conversation, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", conversation):
        raise ValueError("invalid conversation")
    if layer == "L3.1":
        if args["before"] is not None:
            raise ValueError("invalid recent context cursor")
        state = context_store.l31_active_snapshot(owner, conversation, epoch=grant_epoch)
        return {"generation": state["generation"], "summary": None, "turns": state["pending"]+state["protected"]}
    return context_store.archive_turns(owner, conversation, before=args["before"], count_text=count_text)


def layer_response(owner, root, args, *, grant_epoch):
    result = read_layer(owner, root, args, grant_epoch=grant_epoch)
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
