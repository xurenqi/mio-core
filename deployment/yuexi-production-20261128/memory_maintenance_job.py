"""Run a pending L3.2 planning check under the existing signed task permits."""

import time
from contextlib import closing

import auto_memory
import context_store
from auto_memory_job import fingerprint
from l32_transfer import maintenance_corpus as corpus
from model_roles import available
from memory_maintenance_plan import plan, l2_reference, l31_reference

QUESTION = "[YUEXI_L3_MAINTENANCE_V1]"
PREVIEW_QUESTION = "[YUEXI_L3_MAINTENANCE_PREVIEW_V1]"
KIND = "maintenance_plan"


def submit(queue, owner, envelope):
    if envelope["question"] == PREVIEW_QUESTION:
        from l4_preview_job import submit as preview_submit
        return preview_submit(queue, owner, envelope)
    if envelope["question"] != QUESTION or envelope["scope"] != "read":
        raise PermissionError("invalid maintenance task")
    epoch = envelope["grant"]["epoch"]
    if auto_memory.settings_revision(owner, epoch) is None:
        raise PermissionError("automatic memory disabled")
    configured = available("compression")
    with closing(context_store.connect()) as db:
        check = db.execute(
            """SELECT turn_id FROM maintenance_checks
            WHERE owner=? AND grant_epoch=? AND status IN ('waiting_glm','pending')
            ORDER BY turn_id LIMIT 1""",
            (owner, epoch),
        ).fetchone()
    if queue.one("SELECT COUNT(*) n FROM jobs")["n"] >= 512 and not queue.one(
        "SELECT id FROM jobs WHERE owner=? AND request=?", owner, envelope["request_key"]
    ):
        raise PermissionError("maintenance task capacity")
    job_id = queue.submit(owner, envelope["request_key"], QUESTION, "read")
    with queue.tx():
        if not queue.one("SELECT job FROM task_data WHERE job=?", job_id):
            data = {"calls": [], "effects": [], "maintenance_revision":
                    auto_memory.settings_revision(owner, epoch)}
            if configured and check:
                data.update(kind=KIND, maintenance_turn=check["turn_id"])
            else:
                data.update(kind="complete", answer="not_due" if configured else "waiting_glm")
                queue.db.execute(
                    "UPDATE jobs SET state='done',receipt=? WHERE id=?",
                    ('{"maintenance":"' + data["answer"] + '"}', job_id),
                )
            queue.save_data(job_id, data)
    return queue.report(owner, job_id)


def run(queue, owner, job_id, attempt, permit, root):
    data = queue.data(job_id)
    job = queue.job(owner, job_id)
    if data.get("maintenance_active") is True or data.get("maintenance_preview") is True or (job["scope"] == "write" and data.get("source_job")):
        from l4_preview_job import run as preview_run
        return preview_run(queue, owner, job_id, attempt, permit, root)
    job = queue.job(owner, job_id)
    data = queue.data(job_id)
    turn_id = data["maintenance_turn"]
    epoch = job["epoch"]
    revision = data["maintenance_revision"]

    def check_permission(require_permit=True):
        current = queue.job(owner, job_id)
        queue.auth(owner, "read", epoch)
        if (
            revision is None or auto_memory.settings_revision(owner, epoch) != revision
            or current["state"] != "running" or current["attempt"] != attempt
            or permit["scope"] != job["scope"] or (require_permit and time.time() >= permit["expires"])
        ):
            raise PermissionError("maintenance authorization changed")

    def finish(outcome):
        data["kind"] = "complete"
        data["answer"] = outcome
        queue.save_data(job_id, data)
        return {"maintenance": outcome}

    with queue.tx():
        check_permission()
        configured = available("compression")
        documents = corpus(root) if configured else None
        if documents is not None:
            with closing(context_store.connect()) as db, db:
                reserved = db.execute(
                    """UPDATE maintenance_checks SET status='claimed'
                    WHERE owner=? AND turn_id=? AND grant_epoch=?
                    AND status IN ('waiting_glm','pending')""", (owner, turn_id, epoch),
                ).rowcount
        else:
            reserved = 0

    if not reserved:
        outcome = "pending_review" if configured else "waiting_glm"
        queue.commit(owner, job_id, attempt, permit, lambda: finish(outcome), final=True)
        return

    try:
        with queue.tx():
            check_permission()
            reference = l2_reference(owner, root)
            from task_notebook import reference as notebook_reference
            notes=notebook_reference(queue.db,owner,documents)
            recent=l31_reference(owner,turn_id=turn_id)
            check_permission()
        decision = plan(documents, l2=reference, owner=owner, notebook=notes, l31=recent)

        with queue.tx():
            # Persist only a plan under the running job's current grant.
            check_permission(require_permit=False)
            outcome = decision["state"]
            next_stage = False
            from l32_transfer import episodic_documents
            current = dict(episodic_documents(root))
            if any(current.get(name) != text for name,text in documents.items()):
                outcome = "pending_review"
            if outcome == "proposed" and job["scope"] == "write":
                from memory_change_job import COMMIT, stage_organizer
                data.update(kind=COMMIT, candidate_job=job_id, reviewed_corpus=stage_organizer(
                    owner, job_id, epoch, revision, decision, documents, notebook_db=queue.db))
                outcome = "pending_guarded_commit"
                next_stage = True
            with closing(context_store.connect()) as db, db:
                result = db.execute(
                    """UPDATE maintenance_checks SET status=?
                    WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='claimed'""",
                    (outcome, owner, turn_id, epoch),
                )
                if result.rowcount != 1:
                    raise PermissionError("maintenance check changed")
            if next_stage:
                queue.save_data(job_id, data)
            else:
                finish(outcome)
            queue.db.execute(
                "UPDATE jobs SET state=?,step=step+1,attempt=NULL,receipt=? WHERE id=?",
                ("queued" if next_stage else "done", '{"maintenance":"' + outcome + '"}', job_id),
            )

    except Exception as exc:
        from memory_maintenance_plan import MaintenancePlanError
        with queue.tx():
            data["maintenance_error"] = str(exc) if isinstance(exc, MaintenancePlanError) else type(exc).__name__
            queue.save_data(job_id, data)
        # A dispatched GLM request must never be replayed after an unknown outcome.
        with closing(context_store.connect()) as db, db:
            db.execute(
                """UPDATE maintenance_checks SET status='uncertain'
                WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='claimed'""",
                (owner, turn_id, epoch),
            )
        raise
