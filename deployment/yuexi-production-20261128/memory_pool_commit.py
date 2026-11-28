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

def run_pool(queue,owner,job_id,attempt,permit,root,tool_call,proposal,status):
    state=queue.data(job_id)
    job=queue.job(owner,job_id)
    epoch=job["epoch"]
    original=state["candidate_job"]
    meta=proposal["maintenance"]
    pool=meta["pool"]
    docs=json.loads(proposal["source"])
    args=proposal["args"]
    anchor=pool["anchor"]
    sources=pool["revisions"]
    expected=pool_metadata({"path":args["path"],"content":args["content"]},docs)
    if (pool!=expected or args["path"]!="digest/"+anchor or args["expected_revision"]!=sources[anchor]
        or proposal["tool"]!="memory_update" or state["reviewed_corpus"]!=fingerprint(docs)
        or job["scope"]!="write" or permit["scope"]!="write"
        or state["kind"]!="formal_change_commit"):
        raise PermissionError("invalid pool binding")
    victims=sorted(set(sources)-{anchor})
    cursor=state.get("pool_cursor",0)
    if type(cursor)is not int or not 0<=cursor<=len(victims):
        raise PermissionError("invalid pool cursor")
    if cursor == 0 and len(sources) > 24 - job["step"]:
        # Reject before the first pool mutation, including legacy staged plans.
        # Never enlarge the executor ceiling or discover exhaustion mid-pool.
        def stop_before_write():
            state.update(kind="complete", answer="stage_budget_exceeded")
            queue.save_data(job_id, state)
            return {"formal_change":"stage_budget_exceeded"}
        return queue.commit(owner,job_id,attempt,permit,stop_before_write,final=True)
    final=cursor==len(victims)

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
        if cursor==0:
            if any(n not in live or sha(live[n])!=rev for n,rev in sources.items()):
                raise PermissionError("pool evidence changed")
        else:
            if anchor not in live or sha(live[anchor])!=pool["result_revision"]:
                raise PermissionError("consolidated memory changed")
            if any(n in live for n in victims[:cursor-1]):
                raise PermissionError("recycled source reappeared")
            if any(n not in live or sha(live[n])!=sources[n] for n in victims[cursor-1:]):
                raise PermissionError("pool source changed")
        return live

    def effect():
        verify()
        if cursor==0:
            action={"name":"memory_update","args":args}
            target=anchor
            wanted=pool["result_revision"]
        else:
            target=victims[cursor-1]
            action={"name":"memory_trash","args":{"path":"digest/"+target,"expected_revision":sources[target]}}
            wanted="missing"
        path="digest/"+target
        out=receipt(tool_call(root,action,permit["expires"]),path)
        if (out["revision"]!=wanted or not isinstance(out.get("previous_version"),str)
            or time.time()>=permit["expires"]):
            raise TimeoutError("pool effect unconfirmed")
        live=dict(episodic_documents(root))
        if ((cursor==0 and (anchor not in live or sha(live[anchor])!=wanted))
            or (cursor>0 and (target in live or anchor not in live or sha(live[anchor])!=pool["result_revision"]))):
            raise ValueError("pool readback mismatch")
        # Keep existing immutable ReMe snapshots, and verify their exact prior content.
        from memory_change_job import snapshot_content
        previous=snapshot_content(root,{"path":path,"version":out["previous_version"]})
        if sha(previous)!=sources[target]:
            raise ValueError("pool version evidence mismatch")
        state.setdefault("effects",[]).append({k:out[k] for k in ("path","revision","previous_version") if k in out})
        state["pool_cursor"]=cursor+1
        if final:
            state["kind"]="complete"
            state["answer"]="changed"
            if state.get("maintenance_turn") is not None:
                from contextlib import closing
                import context_store
                with closing(context_store.connect()) as db,db:
                    db.execute("""UPDATE maintenance_checks SET status='changed'
                       WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='pending_guarded_commit'""",
                       (owner,state["maintenance_turn"],epoch))
        queue.save_data(job_id,state)
        return {"formal_change":"changed" if final else "pool_partial","completed":cursor+1,"total":len(sources)}
    queue.commit(owner,job_id,attempt,permit,effect,final=final)

