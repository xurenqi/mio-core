"""Commit an exact, approved L3.2 pool using existing guarded ReMe operations."""
import hashlib
import json
import time

import auto_memory
import memory_change_review as review
from auto_memory_job import fingerprint, receipt
from context_model import count_text
from l32_transfer import episodic_documents
from memory_layer_policy import EPISODIC_FILENAME
from memory_layer_config import layer_settings

def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()

def pool_metadata(result,docs):
    anchor=result["path"].removeprefix("digest/")
    content=result["content"]
    if (not 1<=len(docs)<=18 or anchor not in docs
        or any(not EPISODIC_FILENAME.fullmatch(n) for n in docs)
        or not isinstance(content,str) or not content.strip() or len(content.encode())>12000
        or (layer_settings().l32_require_savings and count_text(content)>=sum(count_text(t) for t in docs.values()))):
        raise ValueError("invalid pool proposal")
    return {"anchor":anchor,"revisions":{n:sha(t) for n,t in sorted(docs.items())},
            "result_revision":sha(content)}

def batch_pool_metadata(result,docs,raw):
    """Reuse the pool approval contract with virtual raw sources."""
    carry=result.get("carry_sources",[])
    carry_only=result.get("carry_only",False)
    if (type(carry) is not list or any(type(n) is not str for n in carry)
        or len(carry)!=len(set(carry)) or not set(carry)<=set(raw)
        or type(carry_only) is not bool or not raw or not set(raw)<=set(docs)
        or not 1<=len(docs)<=18 or any(not EPISODIC_FILENAME.fullmatch(n) for n in docs)):
        raise ValueError("invalid raw pool subset")
    revisions={n:sha(t) for n,t in sorted(docs.items())}
    for name,source in raw.items():
        if source["sha256"]!=revisions[name]:
            raise ValueError("raw pool digest mismatch")
    if carry_only:
        anchor=result["path"].removeprefix("digest/")
        if not carry or anchor!=carry[0] or result["content"]!=docs[anchor]:
            raise ValueError("invalid exact carry anchor")
        pool={"anchor":anchor,"revisions":revisions,"result_revision":revisions[anchor]}
        output=anchor
        create=True
    else:
        selected={n:t for n,t in docs.items() if n not in carry}
        pool=pool_metadata(result,selected)
        pool["revisions"]=revisions
        existing=sorted(set(selected)-set(raw))
        if existing:
            output=pool["anchor"] if pool["anchor"] in existing else existing[0]
            create=False
        else:
            identity=json.dumps(["l31-compaction-v1",pool["revisions"],pool["result_revision"]],sort_keys=True)
            output="auto-"+sha(identity)[:32]+".md"
            if output in docs:raise ValueError("raw output collision")
            create=True
    return {**pool,"raw_sources":raw,"output":output,"create":create,
            **({"carry_sources":carry,"carry_only":carry_only} if carry else {})}



def run_pool(queue,owner,job_id,attempt,permit,root,tool_call,proposal,status):
    state=queue.data(job_id)
    job=queue.job(owner,job_id)
    epoch=job["epoch"]
    original=state["candidate_job"]
    meta=proposal["maintenance"]
    pool=meta["pool"]
    docs=json.loads(proposal["source"])
    args=proposal["args"]
    raw=pool.get("raw_sources",{})
    logical=pool["anchor"]
    anchor=pool.get("output",logical)
    create=pool.get("create",False)
    sources=pool["revisions"]
    carry=pool.get("carry_sources",[])
    carry_only=pool.get("carry_only",False)
    result={"path":"digest/"+logical,"content":args["content"],
            **({"carry_sources":carry,"carry_only":carry_only} if carry else {})}
    expected=batch_pool_metadata(result,docs,raw) if raw else pool_metadata(result,docs)
    if (pool!=expected or args["path"]!="digest/"+anchor
        or args["expected_revision"]!=("missing" if create else sources[anchor])
        or proposal["tool"]!=("memory_create" if create else "memory_update") or state["reviewed_corpus"]!=fingerprint(docs)
        or job["scope"]!="write" or permit["scope"]!="write"
        or state["kind"]!="formal_change_commit"):
        raise PermissionError("invalid pool binding")
    victims=sorted(set(sources)-set(raw)-{anchor})
    extras=[name for name in carry if name!=anchor]
    actions=[("anchor",anchor)]+[("trash",name) for name in victims]+[("carry",name) for name in extras]
    cursor=state.get("pool_cursor",0)
    if type(cursor)is not int or not 0<=cursor<len(actions):
        raise PermissionError("invalid pool cursor")
    completed_carry={name for _,name in actions[:cursor] if name in carry}
    if cursor == 0 and len(actions) > 24 - job["step"]:
        # Reject before the first pool mutation, including legacy staged plans.
        # Never enlarge the executor ceiling or discover exhaustion mid-pool.
        def stop_before_write():
            state.update(kind="complete", answer="stage_budget_exceeded")
            queue.save_data(job_id, state)
            return {"formal_change":"stage_budget_exceeded"}
        return queue.commit(owner,job_id,attempt,permit,stop_before_write,final=True)
    final=cursor==len(actions)-1

    def verify():
        queue.auth(owner,"write",epoch)
        active=queue.job(owner,job_id)
        if (active["state"]!="running" or active["attempt"]!=attempt
            or time.time()>=permit["expires"]
            or auto_memory.settings_revision(owner,epoch)!=meta["settings_revision"]
            or status!="approved" or not review.approved(owner,original,epoch,proposal)):
            raise PermissionError("pool authorization changed")
        if "recency" in meta:
            from l32_recency import access_snapshot
            if access_snapshot(owner,meta["recency"])!=meta["recency"]:
                raise PermissionError("memory accessed after planning")
        if "notebook_revision" in meta:
            from task_notebook import reference_revision
            if reference_revision(queue.db,owner)!=meta["notebook_revision"]:
                raise PermissionError("notebook changed after planning")
        live=dict(episodic_documents(root))
        if raw:
            from contextlib import closing
            import context_store
            from l32_transfer import verify_batch_documents
            with closing(context_store.readonly()) as db,db:
                db.execute("BEGIN")
                pending={n:v for n,v in raw.items() if n not in completed_carry}
                verify_batch_documents(db,owner,epoch,meta["settings_revision"],pending,docs)
                for name in completed_carry:
                    saved=db.execute("SELECT path,revision FROM l32_transfer_receipts WHERE owner=? AND turn_id=?",
                                     (owner,raw[name]["turn_id"])).fetchone()
                    if not saved or (saved["path"],saved["revision"])!=("digest/"+name,sources[name]):
                        raise PermissionError("unconfirmed carry receipt")
            if (set(raw)-completed_carry)&set(live):
                raise PermissionError("virtual raw source already materialized")
        if cursor==0:
            if (create and anchor in live) or any(n not in live or sha(live[n])!=rev for n,rev in sources.items() if n not in raw):
                raise PermissionError("pool evidence changed")
        else:
            if anchor not in live or sha(live[anchor])!=pool["result_revision"]:
                raise PermissionError("consolidated memory changed")
            trashed={n for op,n in actions[:cursor] if op=="trash"}
            if any(n in live for n in trashed):
                raise PermissionError("recycled source reappeared")
            if any(n not in live or sha(live[n])!=sources[n] for n in set(victims)-trashed):
                raise PermissionError("pool source changed")
            if any(n not in live or sha(live[n])!=sources[n] for n in completed_carry):
                raise PermissionError("carried raw source changed")
        return live

    def effect():
        verify()
        op,target=actions[cursor]
        is_create=(op=="carry" or (op=="anchor" and create))
        if op=="anchor":
            action={"name":"memory_create" if create else "memory_update","args":args}
            wanted=pool["result_revision"]
        elif op=="carry":
            action={"name":"memory_create","args":{"path":"digest/"+target,"expected_revision":"missing","content":docs[target]}}
            wanted=sources[target]
        else:
            action={"name":"memory_trash","args":{"path":"digest/"+target,"expected_revision":sources[target]}}
            wanted="missing"
        path="digest/"+target
        out=receipt(tool_call(root,action,permit["expires"]),path)
        if (out["revision"]!=wanted or (not is_create and not isinstance(out.get("previous_version"),str))
            or time.time()>=permit["expires"]):
            raise TimeoutError("pool effect unconfirmed")
        live=dict(episodic_documents(root))
        if (anchor not in live or sha(live[anchor])!=pool["result_revision"]
            or (op=="trash" and target in live)
            or (op=="carry" and (target not in live or sha(live[target])!=wanted))):
            raise ValueError("pool readback mismatch")
        # Keep existing immutable ReMe snapshots, and verify their exact prior content.
        if not is_create:
            from memory_change_job import snapshot_content
            previous=snapshot_content(root,{"path":path,"version":out["previous_version"]})
            if sha(previous)!=sources[target]:
                raise ValueError("pool version evidence mismatch")
        state.setdefault("effects",[]).append({k:out[k] for k in ("path","revision","previous_version") if k in out})
        state["pool_cursor"]=cursor+1
        outcome="changed" if final else "pool_partial"
        if final or target in carry:
            from contextlib import closing
            from l32_transfer import confirm_batch_documents, batch_progress
            with closing(auto_memory.connect()) as db,db:
                db.execute("BEGIN IMMEDIATE")
                if time.time()>=permit["expires"]:
                    raise TimeoutError("batch confirmation permit expired")
                queue.auth(owner,"write",epoch)
                if target in carry:
                    confirm_batch_documents(db,owner,epoch,meta["settings_revision"],{target:raw[target]},docs,
                                            path=path,summary_revision=sources[target])
                if final:
                    processed={n:v for n,v in raw.items() if n not in carry}
                    if processed:
                        confirm_batch_documents(db,owner,epoch,meta["settings_revision"],processed,docs,
                                                path="digest/"+anchor,summary_revision=pool["result_revision"])
                if final and state.get("maintenance_turn") is not None:
                    progress=batch_progress(db,owner,epoch,meta["settings_revision"],state["maintenance_turn"])
                    progress.update(raw_committed=len(raw),summary_preserved=len(set(live)-{anchor}-set(carry)))
                    if carry:
                        progress.update(raw_carried=len(carry),raw_organized_or_forgotten=len(raw)-len(carry))
                    outcome="partial" if progress["raw_remaining_at_trigger"]!=0 or progress["summary_preserved"] else "changed"
                    state["maintenance_progress"]=progress
                    result=db.execute("""UPDATE maintenance_checks SET status=?
                       WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='pending_guarded_commit'""",
                       (outcome,owner,state["maintenance_turn"],epoch))
                    if result.rowcount!=1:raise PermissionError("maintenance check changed before confirmation")
                if time.time()>=permit["expires"]:
                    raise TimeoutError("batch confirmation permit expired")
        if final:
            state["kind"]="complete"
            state["answer"]=outcome
            if state.get("maintenance_forced"):
                state["maintenance_force_status"]="partial" if outcome=="partial" or carry else "processed"

        queue.save_data(job_id,state)
        return {"formal_change":outcome,"completed":cursor+1,"total":len(actions),
                **({"maintenance_progress":state["maintenance_progress"]} if final and "maintenance_progress" in state else {})}
    queue.commit(owner,job_id,attempt,permit,effect,final=final)

