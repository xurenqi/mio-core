"""Run a pending L3.2 planning check under the existing signed task permits."""

import time
import json
from contextlib import closing

import auto_memory
import context_store
from auto_memory_job import fingerprint
from l32_transfer import maintenance_corpus as corpus
from model_roles import available
from l4_preview_plan import plan, l2_reference, l31_reference, full_l3_reference
import maintenance_lookup as lookup

QUESTION = "[YUEXI_L3_MAINTENANCE_V1]"
PREVIEW_QUESTION = "[YUEXI_L3_MAINTENANCE_PREVIEW_V1]"
KIND = "maintenance_plan"


def submit(queue, owner, envelope):
    if envelope["question"] != PREVIEW_QUESTION or envelope["scope"] != "read":
        raise PermissionError("invalid maintenance task")
    preview = envelope["question"] == PREVIEW_QUESTION
    epoch = envelope["grant"]["epoch"]
    if lookup.settings_revision(owner, epoch) is None:
        raise PermissionError("automatic memory disabled")
    configured = available("compression")
    with closing(context_store.readonly()) as db:
        check = db.execute(
            """SELECT turn_id FROM maintenance_checks
            WHERE owner=? AND grant_epoch=? AND status IN ('waiting_glm','pending')
            ORDER BY turn_id LIMIT 1""",
            (owner, epoch),
        ).fetchone()
    if not queue.has_capacity() and not queue.one(
        "SELECT id FROM jobs WHERE owner=? AND request=?", owner, envelope["request_key"]
    ):
        raise PermissionError("maintenance task capacity")
    job_id = queue.submit(owner, envelope["request_key"], envelope["question"], "read")
    with queue.tx():
        if not queue.one("SELECT job FROM task_data WHERE job=?", job_id):
            data = {"calls": [], "effects": [], "maintenance_revision":
                    lookup.settings_revision(owner, epoch)}
            if configured and check:
                data.update(kind=KIND, maintenance_turn=check["turn_id"], maintenance_preview=preview)
            else:
                data.update(kind="complete", answer="not_due" if configured else "waiting_glm")
                queue.db.execute(
                    "UPDATE jobs SET state='done',receipt=? WHERE id=?",
                    ('{"maintenance":"' + data["answer"] + '"}', job_id),
                )
            queue.save_data(job_id, data)
    return queue.report(owner, job_id)


def run(queue, owner, job_id, attempt, permit, root):
    job = queue.job(owner, job_id)
    data = queue.data(job_id)
    active = data.get("maintenance_active") is True
    turn_id = data.get("maintenance_turn")
    if active:
        from active_compaction import validate_call
        validate_call(data, owner, job["epoch"])
    epoch = job["epoch"]
    revision = data["maintenance_revision"]
    preview = data.get("maintenance_preview") is True
    if not active and turn_id is not None:
        with closing(context_store.readonly()) as db:
            tier=db.execute("SELECT tier FROM maintenance_checks WHERE owner=? AND turn_id=? AND grant_epoch=?",(owner,turn_id,epoch)).fetchone()
        data["maintenance_tier"]=tier["tier"] if tier else None
        data["maintenance_forced"]=bool(tier and tier["tier"]==5000)
    if not preview and not active and (job["scope"] != "write" or permit["scope"] != "write"
                        or not data.get("source_job")):
        raise PermissionError("formal maintenance requires signed automatic write task")
    if preview and (job["scope"] != "read" or permit["scope"] != "read"):
        raise PermissionError("preview requires read scope")

    def check_permission(require_permit=True):
        current = queue.job(owner, job_id)
        queue.auth(owner, job["scope"], epoch)
        if active:
            validate_call(data, owner, epoch)
        if (
            revision is None or lookup.settings_revision(owner, epoch) != revision
            or current["state"] != "running" or current["attempt"] != attempt
            or permit["scope"] != job["scope"] or (require_permit and time.time() >= permit["expires"])
        ):
            raise PermissionError("maintenance authorization changed")

    def finish(outcome):
        lookup.clear(data)
        if active:
            from active_compaction import finish as finish_active
            from memory_layers import measure_episodic
            current_tokens=measure_episodic(root)
            metrics={"tokens_current":current_tokens,"formal_committed":False,
                     "phase":"planning","task_id":job_id}
            metrics.update(data.get("maintenance_result_metrics",{}))
            metrics["tokens_current"]=current_tokens
            if outcome=="kept" and not data.get("maintenance_error"):
                data["maintenance_error"]="model_keep"
            if outcome=="pending_review" and not data.get("maintenance_error"):
                data["maintenance_error"]="no_reviewable_batch"
            finish_active(data, outcome, data.get("maintenance_error"), metrics)
        else:
            data["kind"] = "complete"
            data["answer"] = outcome
            if data.get("maintenance_forced"):
                data["maintenance_force_status"]="unresolved" if outcome!="changed" else "processed"

        queue.save_data(job_id, data)
        return {"maintenance": outcome}

    with queue.tx():
        check_permission()
        configured = available("compression")
        raw_sources={}
        batch_recent=None
        if configured and not preview and not active:
            # Keep the server's existing 24-action ceiling. Reserve every possible
            # L4 read and following plan, plus one guarded write per selected file.
            if "maintenance_batch_limit" not in data:
                data["maintenance_batch_limit"] = min(18, max(0,
                    24 - job["step"] - (2 + 2 * lookup.MAX_SEARCHES)))
                queue.save_data(job_id, data)
            limit = data["maintenance_batch_limit"]
            if type(limit) is not int or not 0 <= limit <= 18:
                raise PermissionError("invalid maintenance action budget")
            documents = None
            if limit:
                from l32_transfer import batch_documents,episodic_documents
                with closing(context_store.readonly()) as db,db:
                    db.execute("BEGIN")
                    turn=db.execute("SELECT conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,turn_id)).fetchone()
                    if not turn:
                        raise PermissionError("maintenance source turn unavailable")
                    session=db.execute("SELECT generation FROM sessions WHERE owner=? AND conversation=?",(owner,turn["conversation"])).fetchone()
                    if not session or session["generation"]!=turn["generation"]:
                        raise PermissionError("maintenance source generation changed")
                    documents,raw_sources,batch_recent=batch_documents(
                        db,owner,turn["conversation"],epoch,revision,dict(episodic_documents(root)),
                        max_documents=limit,through=turn_id)
                    if not documents:documents=None
        elif configured and preview:
            from l32_transfer import batch_documents,episodic_documents
            with closing(context_store.readonly()) as db,db:
                db.execute("BEGIN")
                turn=db.execute("SELECT conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,turn_id)).fetchone()
                if not turn:
                    raise PermissionError("preview source turn unavailable")
                session=db.execute("SELECT generation FROM sessions WHERE owner=? AND conversation=?",(owner,turn["conversation"])).fetchone()
                if not session or session["generation"]!=turn["generation"]:
                    raise PermissionError("preview source generation changed")
                documents,raw_sources,batch_recent=batch_documents(
                    db,owner,turn["conversation"],epoch,revision,dict(episodic_documents(root)),through=turn_id)
                if not documents:documents=None
        else:
            documents = corpus(root) if configured else None
        if documents is not None and active:
            reserved = True
        elif documents is not None and preview:
            with closing(context_store.readonly()) as db:
                reserved = bool(db.execute(
                    "SELECT 1 FROM maintenance_checks WHERE owner=? AND turn_id=? AND grant_epoch=? AND status IN ('pending','waiting_glm')",
                    (owner,turn_id,epoch)).fetchone())
        elif documents is not None:
            with closing(context_store.connect()) as db, db:
                if lookup.KEY in data:
                    reserved = bool(db.execute(
                        "SELECT 1 FROM maintenance_checks WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='claimed'",
                        (owner,turn_id,epoch)).fetchone())
                else:
                    continuation=data.get("maintenance_parent")
                    if continuation:
                        from l32_transfer import valid_continuation
                        if not valid_continuation(queue,owner,continuation,data,epoch):
                            raise PermissionError("invalid maintenance continuation")
                    reserved = db.execute(
                        """UPDATE maintenance_checks SET status='claimed'
                        WHERE owner=? AND turn_id=? AND grant_epoch=?
                        AND (status IN ('waiting_glm','pending') OR (? AND status='partial'))""", (owner, turn_id, epoch,bool(continuation)),
                    ).rowcount
        else:
            reserved = 0

    if not reserved:
        outcome = "pending_review" if configured else "waiting_glm"
        queue.commit(owner, job_id, attempt, permit, lambda: finish(outcome), final=not active)
        return

    try:
        with queue.tx():
            check_permission()
            reference = l2_reference(owner, root)
            from task_notebook import reference as notebook_reference
            notes=notebook_reference(queue.db,owner,documents)
            recent=batch_recent if batch_recent is not None else (l31_reference(owner, data["chat"]["conversation"]) if active else l31_reference(owner,turn_id=turn_id))
            full_l3=full_l3_reference(owner,root,raw_sources,epoch,conversation=data["chat"]["conversation"]) if active else full_l3_reference(owner,root,raw_sources,epoch,turn_id=turn_id)
            # All read-only context is bound to the same existing retry fingerprint.
            if not active and full_l3["l31_protected"]!=recent:
                raise PermissionError("maintenance reference changed")
            recent=full_l3["l31_protected"]
            try:
                lc=lookup.get(data,documents,reference,notes,full_l3,revision)
            except ValueError:
                lc=None
            check_permission()
        if lc is None:
            decision={"state":"pending_review","reason":"maintenance_reference_changed"}
        elif lc["pending"] is not None:
            lookup.advance(queue,owner,job_id,attempt,permit,data)
            return
        else:
            decision = plan(documents, l2=reference, owner=owner, notebook=notes, l31=recent, l4_context=lc, history_retry=data.get("maintenance_history_review")==1, source_retry=data.get("maintenance_source_review")==1, source_diagnostic=data.get("maintenance_source_diagnostic"), allow_forgetting=True, force=data.get("maintenance_forced",False), raw_sources=raw_sources, full_l3=full_l3)

        with queue.tx():
            # Persist only a plan under the running job's current grant.
            check_permission(require_permit=False)
            outcome = decision["state"]
            if "format_diagnostic" in decision:
                data["maintenance_format_diagnostic"] = decision["format_diagnostic"]
            next_stage = False
            from l32_transfer import episodic_documents
            current = dict(episodic_documents(root))
            changed=any(current.get(name) != text for name,text in documents.items() if name not in raw_sources)
            if raw_sources:
                from l32_transfer import verify_batch_documents
                try:
                    with closing(context_store.readonly()) as db,db:
                        db.execute("BEGIN")
                        verify_batch_documents(db,owner,epoch,revision,raw_sources,documents)
                    changed=changed or bool(set(raw_sources)&set(current))
                except PermissionError:
                    changed=True
            if changed:
                outcome = "pending_review"
                decision={"state":"pending_review","reason":"maintenance_reference_changed"}
            from memory_layer_config import layer_settings
            if "source_diagnostic" in decision:
                if not data.get("maintenance_source_review"):
                    data["maintenance_source_first_diagnostic"]=decision["source_diagnostic"]
                data["maintenance_source_diagnostic"] = decision["source_diagnostic"]
                # Reserve guarded writes even for jobs carrying an older batch limit.
                if (not preview and not active and not data.get("maintenance_source_review")
                    and job["step"] + 2 + len(documents) <= 24):
                    data[lookup.KEY] = lc
                    data["maintenance_source_review"] = 1
                    queue.save_data(job_id, data)
                    queue.db.execute("UPDATE jobs SET state='queued',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                                     ('{"maintenance":"source_replan_requested"}', job_id))
                    return
            if (layer_settings().l32_auto_replan and preview and not changed and lc is not None and outcome=="pending_review"
                and decision.get("reason")=="unqualified_historical_state"
                and not data.get("maintenance_history_review")):
                # Save only a fixed flag/diagnostic, not the rejected proposal.
                # Bind the next step to the identical evidence and settings.
                data[lookup.KEY]=lc
                data["maintenance_history_review"]=1
                data["maintenance_history_first_diagnostic"]=decision.get("history_diagnostic",{})
                queue.save_data(job_id,data)
                queue.db.execute("UPDATE jobs SET state='queued',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                                 ('{"maintenance":"historical_replan_requested"}',job_id))
                return
            if outcome == "lookup":
                lookup.stage(data,lc,decision["request"])
                queue.save_data(job_id,data)
                queue.db.execute(
                    "UPDATE jobs SET state='queued',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                    ('{"maintenance":"lookup_requested"}',job_id))
                return
            if active:
                data.setdefault("context", {}).setdefault("summary_calls", 0)
                data["context"]["summary_calls"] += 1
                if decision.get("reason"):
                    data["maintenance_error"] = decision["reason"]
                from context_model import count_text
                from memory_layers import measure_episodic
                actual=measure_episodic(root)
                chosen_names=decision.get("pool_sources",[])
                chosen_tokens=sum(count_text(documents[n]) for n in chosen_names)
                data["maintenance_result_metrics"]={
                    "tokens_before":actual,"batch_documents":len(documents),
                    "selected_documents":len(chosen_names),
                    "tokens_estimated_after":actual-chosen_tokens+count_text(decision["content"])
                        if outcome=="proposed" else actual}
                if outcome == "proposed":
                    from memory_change_job import stage_organizer
                    from l32_pool_selection import selected
                    data["maintenance_corpus_sha"] = stage_organizer(
                        owner, job_id, epoch, revision, decision,
                        selected(documents, decision["pool_sources"]), notebook_db=queue.db)
                    data["maintenance_candidate"] = True
                    outcome = "pending_guarded_commit"
                receipt = finish(outcome)
                queue.db.execute(
                    "UPDATE jobs SET state='queued',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                    (json.dumps(receipt), job_id))
                return
            if preview:
                # Do not consume pending checks, retain model text, or stage a write.
                from queue_guard import digest
                from l4_preview_recency import entries as parsed_entries
                from l4_evidence import INHERITED_ITEM, MARK
                proposal=decision.get("content","") if outcome=="proposed" else ""
                parsed=parsed_entries(proposal) or []
                refs=sorted({int(m[1]) for _,body,_ in parsed
                             if body.endswith("】") and MARK in body
                             for m in INHERITED_ITEM.finditer(body.rsplit(MARK,1)[1])})
                summary={"preview":True,"outcome":outcome,"documents":len(documents),
                         "lookup_count":len(lc["results"]) if lc is not None else 0,
                         "proposal_entries":len(parsed),
                         "preserved_documents":decision.get("preserved_documents"),
                         "selected_documents":decision.get("selected_documents",len(decision.get("pool_sources",[]))),
                         "l4_reference_ids":refs,"proposal_sha":digest(proposal) if proposal else None}
                from l32_pool_selection import partition
                review_sources,_=partition(documents)
                # Sources can be reviewed even when a proposal is rejected; never retain rejected output.
                if len(json.dumps(review_sources,ensure_ascii=False).encode())<=16000:
                    summary["review_sources"]=review_sources
                else:summary["review_sources_omitted"]=True
                if proposal:
                    summary["proposal_text"]=proposal
                    summary["forgotten_sources"]=decision.get("forgotten_sources",[])
                if decision.get("reason"):summary["reason"]=decision["reason"]
                summary["history_review_count"]=int(data.get("maintenance_history_review",0))
                if "maintenance_history_first_diagnostic" in data:summary["history_first_diagnostic"]=data.pop("maintenance_history_first_diagnostic")
                if "history_diagnostic" in decision:summary["history_diagnostic"]=decision["history_diagnostic"]
                if "compression" in decision:summary["compression"]=decision["compression"]
                lookup.clear(data)
                data.update(kind="complete",answer=json.dumps(summary,ensure_ascii=False))
                queue.save_data(job_id,data)
                queue.db.execute("UPDATE jobs SET state='done',step=step+1,attempt=NULL,receipt=? WHERE id=?",
                                 ('{"maintenance":"preview_complete"}',job_id))
                return
            lookup.clear(data)
            if decision.get("reason"):
                data["maintenance_error"]=decision["reason"]
            if outcome == "proposed" and job["scope"] == "write":
                if "source_decisions" in decision:data["maintenance_source_decisions"]=decision["source_decisions"]
                from memory_change_job import COMMIT, stage_organizer
                from l32_pool_selection import selected
                chosen = selected(documents, decision["pool_sources"])
                data.update(kind=COMMIT, candidate_job=job_id, reviewed_corpus=stage_organizer(
                    owner, job_id, epoch, revision, decision, chosen, notebook_db=queue.db,
                    raw_sources={n:s for n,s in raw_sources.items() if n in chosen}))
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
        from l4_preview_plan import MaintenancePlanError
        with queue.tx():
            current_data=queue.data(job_id)
            current_data["maintenance_error"] = str(exc) if isinstance(exc, MaintenancePlanError) else type(exc).__name__
            queue.save_data(job_id, current_data)
        # A preview never changes maintenance-check state.
        if preview or active:
            raise
        # A dispatched GLM request must never be replayed after an unknown outcome.
        with closing(context_store.connect()) as db, db:
            db.execute(
                """UPDATE maintenance_checks SET status='uncertain'
                WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='claimed'""",
                (owner, turn_id, epoch),
            )
        raise
