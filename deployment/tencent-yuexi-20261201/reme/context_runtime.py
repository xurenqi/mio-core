"""L3.1 rolling context: raw recent turns only, with no model summarization."""

from pathlib import Path

import cognition_context
from cognition_prompts import prompt
from context_model import settings
from reme_runtime import owner_root

APP = Path("/opt/mio-yuexi/reme")


def instructions():
    return prompt("ds_l0") + "\n\n[L1]\n" + prompt("ds_l1")


def initialize(state, owner, conversation, current, epoch=None):
    snapshot, messages = cognition_context.messages(
        owner, owner_root(owner), conversation, current, state["chat"].get("write_allowed", False), epoch=epoch,
    )
    state["chat"]["message"] = current
    state["context"] = {
        "generation": snapshot["generation"], "revision": snapshot["revision"],
        "status": "append_only_raw_context", "summary_calls": 0, "budget": settings()["budget"],
        "recent_turns": len(snapshot["pending"])+len(snapshot["protected"]),
        "protected_turns": 5,
        "l33_revision": snapshot["l33_revision"],
    }
    state["messages"] = messages
    if epoch is not None:
        from l32_citations import inject_context
        state["context"]["l32"] = inject_context(state, owner_root(owner), owner, epoch)
    state["context"]["l33_message_index"] = next(i for i,m in enumerate(state["messages"]) if m["role"]=="user" and m["content"].startswith("L3.3 月汐留给自己的历史留言（"))
    state["kind"] = "model"


def compress_action(queue, owner, job_id, attempt, permit, core_token):
    """Retire already-queued legacy stages through the same signed action receipt."""
    def effect():
        state = queue.data(job_id)
        chat = state["chat"]
        initialize(state, owner, chat["conversation"], chat["message"], queue.job(owner, job_id)["epoch"])
        queue.save_data(job_id, state)
        return {"context": "raw_window", "summary_calls": 0}

    queue.commit(owner, job_id, attempt, permit, effect)
