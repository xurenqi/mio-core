"""Candidate stage for the existing signed queue. Never issues a tool call."""

import json
import time

import auto_memory
import auto_memory_candidate

PREFIX = "[YUEXI_AUTO_MEMORY_CANDIDATE_V1]\n"


def extract(queue, owner, job_id, attempt, permit, run_model):
    """Run once under a bound lease. run_model must be a tool-free provider call."""
    job = queue.job(owner, job_id)
    state = queue.data(job_id)
    source = state["auto_memory"]
    epoch = job["epoch"]
    revision = source["settings_revision"]

    def live_job():
        current = queue.job(owner, job_id)
        queue.auth(owner, current["scope"], epoch)
        return (
            current["state"] == "running"
            and current["attempt"] == attempt
            and time.time() < permit["expires"]
            and auto_memory.settings_revision(owner, epoch) == revision
        )

    with queue.tx():
        if not live_job():
            return "cancelled"
        batch = auto_memory.claim_batch(
            owner, source["conversation"], source["generation"], source["source_sha"],
            epoch, revision,
        )

    request = auto_memory_candidate.request(batch)
    if request is None:
        return "no_eligible_sources"
    with queue.tx():
        if not live_job():
            return "cancelled"
    if source["source_sha"].startswith("archive:"):
        from cognition_prompts import prompt
        from model_roles import structured
        result = structured("compression", [
            {"role": "system", "content": prompt("qwen_l32") + "\n\n" + request["instructions"]},
            {"role": "user", "content": json.dumps(request["sources"], ensure_ascii=False)},
        ], max_tokens=1024)
    else:
        result = run_model(request)
    candidate = auto_memory_candidate.validate(result, request)
    if candidate is None:
        return "no_candidate"

    with queue.tx():
        if not live_job():
            return "cancelled"
        saved = auto_memory.save_candidate(
            owner, source["conversation"], source["generation"], source["source_sha"],
            epoch, revision, candidate,
        )
        return candidate["status"] if saved else "source_changed"


def core_candidate(send, model, payload):
    """Single JSON model request with source data placed in a separate user turn."""
    data = json.loads(payload)
    if not isinstance(data, dict) or set(data) != {"instructions", "sources"}:
        raise ValueError("invalid daily memory payload")
    sources = data["sources"]
    if not isinstance(sources, list) or not sources or any(
        not isinstance(source, dict) or set(source) != {"id", "text"}
        or type(source["id"]) is not int or not isinstance(source["text"], str)
        for source in sources
    ):
        raise ValueError("invalid daily memory sources")
    checked = auto_memory_candidate.request(sources)
    if checked != data:
        raise ValueError("invalid daily memory instructions or sources")
    response = send({
        "model": model,
        "messages": [
            {"role": "system", "content": checked["instructions"]},
            {"role": "user", "content": json.dumps(sources, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"},
        "max_tokens": 1024,
        "temperature": 0.1,
        "thinking": {"type": "disabled"},
    })
    choice = response["choices"][0]
    if choice.get("finish_reason") != "stop" or choice["message"].get("tool_calls"):
        raise ValueError("candidate generation did not complete")
    return json.loads(choice["message"]["content"])


def schedule(state, owner, epoch, conversation, generation, source_sha):
    """Schedule one extraction after this chat's normal answer is ready."""
    revision = auto_memory.settings_revision(owner, epoch)
    if revision is not None:
        state["auto_memory"] = {
            "conversation": conversation,
            "generation": generation,
            "source_sha": source_sha,
            "settings_revision": revision,
        }


def finish(queue, owner, job_id, attempt, permit, core_token):
    import agent

    def run_model(payload):
        result = agent.core_call(
            "tools/call",
            {"name": "yuexi_analyze", "arguments": {
                "prompt": PREFIX + json.dumps(payload, ensure_ascii=False),
            }},
            core_token,
        )
        return json.loads("\n".join(
            part["text"] for part in result["content"] if part["type"] == "text"
        ))

    try:
        outcome = extract(queue, owner, job_id, attempt, permit, run_model)
    except Exception:
        # A claimed source is never sent a second time after an unknown outcome.
        outcome = "uncertain"

    with queue.tx():
        job = queue.job(owner, job_id)
        if job["state"] != "running" or job["attempt"] != attempt:
            return
        queue.auth(owner, job["scope"], job["epoch"])
        state = queue.data(job_id)
        state["auto_memory_status"] = outcome
        state["kind"] = "complete"
        queue.save_data(job_id, state)
        queue.db.execute(
            "UPDATE jobs SET state='done',step=step+1,attempt=NULL WHERE id=?", (job_id,)
        )
