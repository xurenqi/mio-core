"""Stage DS formal mutations for independent review and guarded execution."""

import hashlib
import json
import re
import time
from contextlib import closing

import context_store
import memory_change_review as review
from auto_memory_job import corpus, fingerprint, receipt
from memory_layer_config import layer_settings
from memory_layer_policy import EPISODIC_FILENAME, L2_CHARACTER_LIMIT, episodic_tokens, l3_write_allowed

L2_PATH = "digest/yuexi_l2_index.md"
MUTATIONS = {"memory_create", "memory_update", "memory_trash", "memory_restore"}
RESUME = "[YUEXI_RESUME_MEMORY_CHANGE_V1]"
REVIEW = "formal_change_review"
COMMIT = "formal_change_commit"


def prepare(queue, owner, job_id, attempt, permit, state, pending, *, automatic_source=None):
    """Store the validated proposal without invoking a mutating ReMe tool."""
    name, args = pending["name"], pending["args"]
    if name not in MUTATIONS or not re.fullmatch(r"digest/[A-Za-z0-9_-]+\.md", args["path"]):
        raise PermissionError("only formal digest paths are mutable")
    source = automatic_source or (state.get("chat") or {}).get("message")
    if source is None:
        source = next((m["content"] for m in state["messages"] if m["role"] == "user"), None)
    if not isinstance(source, str) or not source.strip():
        raise PermissionError("missing signed source")
    proposal = {"tool": name, "args": args, "source": source, "source_sha": review.digest(source)}
    if automatic_source:
        proposal["automatic_source_sha"] = state["auto_memory"]["source_sha"]
    epoch = queue.job(owner, job_id)["epoch"]

    def effect():
        review.stage(owner, job_id, epoch, proposal)
        state.pop("pending", None)
        state["kind"] = REVIEW
        state["candidate_job"] = job_id
        queue.save_data(job_id, state)
        return {"formal_change": "pending"}
    queue.commit(owner, job_id, attempt, permit, effect)


def load_candidate(owner, candidate_job, epoch):
    with closing(context_store.connect()) as db:
        row = db.execute(
            """SELECT proposal,proposal_sha,status FROM layer_change_candidates
            WHERE owner=? AND job_id=? AND grant_epoch=?""",
            (owner, candidate_job, epoch),
        ).fetchone()
    if not row:
        raise PermissionError("candidate unavailable")
    proposal = json.loads(row["proposal"])
    if review.digest(proposal) != row["proposal_sha"] or review.digest(proposal["source"]) != proposal["source_sha"]:
        raise PermissionError("candidate source or contents changed")
    return proposal, row["status"]


def submit_resume(queue, owner, envelope):
    original = envelope["question"].removeprefix(RESUME)
    epoch = envelope["grant"]["epoch"]
    if envelope["scope"] != "write" or not re.fullmatch("[a-f0-9]{32}", original):
        raise PermissionError("invalid resume request")
    old = queue.job(owner, original)
    old_data = queue.data(original)
    candidate_job = old_data.get("candidate_job", original)
    if old["epoch"] != epoch or old["state"] != "done" or old_data.get("answer") != "waiting_glm":
        raise PermissionError("only known waiting reviews can resume")
    existing = queue.one("SELECT id FROM jobs WHERE owner=? AND request=?", owner, envelope["request_key"])
    if existing and queue.one("SELECT job FROM task_data WHERE job=?", existing["id"]):
        if queue.data(existing["id"]).get("candidate_job") != candidate_job:
            raise PermissionError("resume request conflict")
        return queue.report(owner, existing["id"])
    _, status = load_candidate(owner, candidate_job, epoch)
    if status != "waiting_glm":
        raise PermissionError("candidate is no longer waiting")
    if not queue.has_capacity() and not queue.one(
        "SELECT id FROM jobs WHERE owner=? AND request=?", owner, envelope["request_key"]
    ):
        raise PermissionError("task capacity")
    job_id = queue.submit(owner, envelope["request_key"], envelope["question"], "write")
    with queue.tx():
        if not queue.one("SELECT job FROM task_data WHERE job=?", job_id):
            queue.save_data(job_id, {"kind": REVIEW, "candidate_job": candidate_job, "calls": [], "effects": []})
    return queue.report(owner, job_id)


def stage_result(queue, job_id, data, status, next_kind=None):
    data["kind"] = next_kind or "complete"
    if not next_kind:
        data["answer"] = status
    queue.save_data(job_id, data)
    return {"formal_change": status}


def run(queue, owner, job_id, attempt, permit, root, tool_call, supplement=None):
    data = queue.data(job_id)
    epoch = queue.job(owner, job_id)["epoch"]
    original = data["candidate_job"]
    proposal, status = load_candidate(owner, original, epoch)
    if proposal.get("maintenance", {}).get("pool") is not None:
        from memory_pool_commit import run_pool
        return run_pool(queue, owner, job_id, attempt, permit, root, tool_call, proposal, status)
    args, name = proposal["args"], proposal["tool"]
    file = args["path"].removeprefix("digest/")

    def check(require_permit=True):
        queue.auth(owner, "write", epoch)
        if "autonomous_memory" in proposal:
            from autonomous_save import verify_review
            verify_review(queue,owner,job_id,epoch,proposal,data)
        if "automatic_source_sha" in proposal:
            from auto_memory import settings_revision
            from auto_memory_job import candidate
            source_job = queue.data(original)
            metadata = source_job["auto_memory"]
            if (settings_revision(owner, epoch) != metadata["settings_revision"]
                    or metadata["source_sha"] != proposal["automatic_source_sha"]
                    or candidate(owner, source_job)["evidence"] != proposal["source"]):
                raise PermissionError("automatic source changed")
        if "maintenance" in proposal:
            from auto_memory import settings_revision
            if settings_revision(owner, epoch) != proposal["maintenance"]["settings_revision"]:
                raise PermissionError("maintenance authorization changed")
        if "cognition" in proposal:
            from auto_memory import settings_revision
            meta = proposal["cognition"]
            if settings_revision(owner, epoch) != meta["settings_revision"]:
                raise PermissionError("cognition authorization changed")
            with closing(context_store.connect()) as db:
                session = db.execute(
                    "SELECT generation FROM sessions WHERE owner=? AND conversation=?",
                    (owner, meta["conversation"]),
                ).fetchone()
                if not session or session["generation"] != meta["generation"]:
                    raise PermissionError("cognition source generation changed")
                for proof in json.loads(proposal["source"]):
                    column, value = ("id", proof["turn_id"]) if "turn_id" in proof else ("request_key", proof["request_key"])
                    row = db.execute(
                        f"SELECT user FROM turns WHERE owner=? AND conversation=? AND generation=? AND {column}=? AND assistant IS NOT NULL",
                        (owner, meta["conversation"], meta["generation"], value),
                    ).fetchone()
                    if not row or row["user"] != proof["quote"]:
                        raise PermissionError("cognition evidence changed")
        active = queue.job(owner, job_id)
        if active["state"] != "running" or active["attempt"] != attempt or (require_permit and time.time() >= permit["expires"]):
            raise PermissionError("formal change authorization expired")

    if data["kind"] == REVIEW:
        exchange = data.get("evidence_exchange", [])
        cognition = proposal.get("cognition")
        mode = data.get("evidence_phase", "review")
        with queue.tx():
            check()
            docs = corpus(root)
            if mode == "review" and not exchange:
                if not review.begin(owner, original, epoch, proposal, allow_waiting=True):
                    raise PermissionError("candidate already reviewed")
            elif status != "reviewing":
                raise PermissionError("evidence exchange no longer active")
        try:
            decision, reason = None, None
            next_mode = None
            version_conflict = False
            if "autonomous_memory" in proposal:
                from memory_revision_check import conflict
                version_conflict=conflict(root,args)
            if version_conflict:
                decision, reason = "rejected", "Program preflight: revision_conflict; no mutation attempted"
            elif docs is None:
                decision = "rejected"
            elif mode == "supplement":
                if not cognition or supplement is None or not exchange:
                    raise PermissionError("supplement not authorized")
                # Search only the proposal's original owner's completed conversation generation.
                with closing(context_store.connect()) as db:
                    rows = db.execute(
                        """SELECT id, substr(user,1,500) AS user FROM turns
                        WHERE owner=? AND conversation=? AND generation=? AND assistant IS NOT NULL
                        ORDER BY id DESC LIMIT 5""",
                        (owner, cognition["conversation"], cognition["generation"]),
                    ).fetchall()
                evidence = [dict(row) for row in rows]
                answer = supplement(proposal, exchange[-1]["question"], evidence)
                exchange[-1].update(evidence=evidence, response=answer)
                next_mode = "review"
            else:
                source = dict(proposal)
                if exchange:
                    source["evidence_exchange"] = exchange
                if name == "memory_restore":
                    source["restore_content"] = snapshot_content(root, args)
                reviewed = review.review(source, docs)
                if isinstance(reviewed, dict):
                    decision, reason = reviewed["decision"], reviewed["reason"]
                else:
                    decision = reviewed
                if decision == "needs_evidence" and cognition and supplement is not None and not exchange:
                    exchange.append({"question": reason})
                    next_mode = "supplement"
                elif decision == "needs_evidence" and exchange:
                    reason = "Supplement limit reached: " + reason
            with queue.tx():
                check(require_permit=False)
                if next_mode:
                    data.update(evidence_phase=next_mode, evidence_exchange=exchange)
                    result = stage_result(queue, job_id, data, next_mode, REVIEW)
                else:
                    if not review.record_decision(owner, original, epoch, proposal, decision, reason=reason):
                        raise PermissionError("review receipt changed")
                    if decision == "approved":
                        data["reviewed_corpus"] = fingerprint(docs)
                        if name == "memory_restore":
                            data["reviewed_snapshot"] = review.digest(source["restore_content"])
                    result = stage_result(queue, job_id, data, "revision_conflict" if version_conflict else decision, COMMIT if decision == "approved" else None)
                queue.db.execute(
                    "UPDATE jobs SET state=?,step=step+1,attempt=NULL,receipt=? WHERE id=?",
                    ("queued" if next_mode or decision == "approved" else "done", json.dumps(result), job_id),
                )
        except Exception:
            review.record_decision(owner, original, epoch, proposal, "uncertain")
            raise
        return

    def apply():
        check()
        if status != "approved" or not review.approved(owner, original, epoch, proposal):
            raise PermissionError("formal mutation requires exact approval")
        if "autonomous_memory" in proposal:
            from memory_revision_check import conflict
            if conflict(root,args):
                return stage_result(queue,job_id,data,"revision_conflict")
        if "maintenance" in proposal:
            from l32_transfer import maintenance_corpus
            docs = maintenance_corpus(root)
        else:
            docs = corpus(root)
        if docs is None or fingerprint(docs) != data["reviewed_corpus"]:
            return stage_result(queue, job_id, data, "stale")
        content = args.get("content", "")
        if name == "memory_restore":
            content = snapshot_content(root, args)
            if review.digest(content) != data["reviewed_snapshot"]:
                return stage_result(queue, job_id, data, "stale")
        if args["path"] == L2_PATH and len(content) > L2_CHARACTER_LIMIT:
            return stage_result(queue, job_id, data, "capacity")
        if "maintenance" in proposal:
            from context_model import count_text
            if (name != "memory_update" or not EPISODIC_FILENAME.fullmatch(file)
                    or docs.get(file) != proposal["source"]
                    or count_text(content) >= count_text(proposal["source"])):
                return stage_result(queue, job_id, data, "stale")
        if EPISODIC_FILENAME.fullmatch(file):
            from context_model import count_text
            used = episodic_tokens(docs, count_text)
            projected = used - count_text(docs.get(file, "")) + count_text(content)
            if not l3_write_allowed(used, projected, layer_settings()):
                return stage_result(queue, job_id, data, "capacity")
        if name == "memory_create" and any(snapshot_directory(root, args["path"]).glob("*.json")):
            return stage_result(queue, job_id, data, "recycled")
        check()
        raw_result = tool_call(root, {"name": name, "args": args}, permit["expires"])
        # Guard reports these exact errors before any mutation/snapshot.
        if ("autonomous_memory" in proposal and raw_result.get("isError") is True
                and raw_result.get("answer") in ("Error: revision conflict; fetch again","Error: already exists","Error: missing document")):
            return stage_result(queue,job_id,data,"revision_conflict")
        result = receipt(raw_result, args["path"])
        if time.time() >= permit["expires"]:
            raise TimeoutError("formal mutation unconfirmed")
        data.setdefault("effects", []).append({
            k: result[k] for k in ("path", "revision", "previous_version") if k in result
        })
        return stage_result(queue, job_id, data, "changed")
    queue.commit(owner, job_id, attempt, permit, apply, final=True)


def snapshot_directory(root, path):
    return root / "private-history" / hashlib.sha256(path.encode()).hexdigest()


def snapshot_content(root, args):
    version = args["version"]
    if not re.fullmatch("[a-f0-9]{32}", version):
        raise ValueError("invalid restore version")
    base = root / "private-history"
    path = snapshot_directory(root, args["path"]) / (version + ".json")
    if path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
        raise PermissionError("invalid restore snapshot path")
    with path.open("rb") as stream:
        raw = stream.read(64001)
    if len(raw) > 64000:
        raise ValueError("restore snapshot exceeds review budget")
    result = json.loads(raw)
    text = result["content"]
    if (
        result.get("path") != args["path"] or result.get("version") != version
        or hashlib.sha256(text.encode()).hexdigest() != result.get("sha256")
    ):
        raise ValueError("restore snapshot failed provenance verification")
    return text


def stage_organizer(owner, job_id, epoch, revision, result, documents, *, notebook_db=None, raw_sources=None):
    """Convert one Qwen consolidation into an approved, exact memory proposal."""
    name = result["path"].removeprefix("digest/")
    if not EPISODIC_FILENAME.fullmatch(name) or name not in documents:
        raise ValueError("organizer target outside L3.2")
    previous = documents[name]
    payload = {
        "tool": "memory_update",
        "args": {"path": result["path"], "content": result["content"],
                 "expected_revision": hashlib.sha256(previous.encode()).hexdigest()},
        "source": previous, "source_sha": review.digest(previous),
        "maintenance": {"settings_revision": revision},
    }
    if result.get("pool") is True:
        from memory_pool_commit import pool_metadata
        if raw_sources:
            from memory_pool_commit import batch_pool_metadata
            from l32_transfer import verify_batch_documents
            with closing(context_store.readonly()) as db,db:
                db.execute("BEGIN")
                verify_batch_documents(db,owner,epoch,revision,raw_sources,documents)
            pool=batch_pool_metadata(result,documents,raw_sources)
            payload["maintenance"]["pool"]=pool
            payload["args"]["path"]="digest/"+pool["output"]
            payload["args"]["expected_revision"]="missing" if pool["create"] else pool["revisions"][pool["output"]]
            payload["tool"]="memory_create" if pool["create"] else "memory_update"
        else:
            payload["maintenance"]["pool"] = pool_metadata(result, documents)
        if "recency" in result:
            from l32_recency import access_snapshot
            if access_snapshot(owner, result["recency"]) != result["recency"]:
                raise PermissionError("memory accessed during planning")
            payload["maintenance"]["recency"] = result["recency"]
        if "notebook_revision" in result:
            from task_notebook import reference_revision
            if notebook_db is None or reference_revision(notebook_db,owner)!=result["notebook_revision"]:
                raise PermissionError("notebook changed during planning")
            payload["maintenance"]["notebook_revision"]=result["notebook_revision"]
        payload["source"] = json.dumps(documents, ensure_ascii=False, sort_keys=True)
        payload["source_sha"] = review.digest(payload["source"])
    review.stage(owner, job_id, epoch, payload)
    if not review.begin(owner, job_id, epoch, payload) or not review.record_decision(
        owner, job_id, epoch, payload, "approved", reason="L3.2 organizer consolidation",
    ):
        raise PermissionError("organizer receipt changed")
    return fingerprint(documents)
