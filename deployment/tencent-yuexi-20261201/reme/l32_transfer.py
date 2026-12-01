"""Deterministic rollover using the existing signed ReMe queue."""
import hashlib
import json
import time
from contextlib import closing
from pathlib import Path
import auto_memory

MODE = "l32_transfer_v1"
BATCH = 2

def ledger(db):
    db.execute("""CREATE TABLE IF NOT EXISTS l32_transfer_receipts(
        owner TEXT NOT NULL, turn_id INTEGER NOT NULL, path TEXT NOT NULL,
        revision TEXT NOT NULL, PRIMARY KEY(owner,turn_id))""")

def boundary(db, owner, conv, gen):
    return db.execute("""SELECT id FROM turns WHERE owner=? AND conversation=? AND generation=?
        AND assistant IS NOT NULL ORDER BY id DESC LIMIT 1 OFFSET 4""", (owner,conv,gen)).fetchone()

def stage(owner, conv, epoch):
    with closing(auto_memory.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        c = auto_memory.setting(db,owner)
        if not c or not c["enabled"] or c["grant_epoch"] != epoch:
            return None
        session = db.execute("SELECT generation FROM sessions WHERE owner=? AND conversation=?", (owner,conv)).fetchone()
        if not session:
            return None
        gen = session["generation"]
        end = boundary(db,owner,conv,gen)
        if not end:
            return None
        ledger(db)
        rows = db.execute("""SELECT t.id,t.user,t.assistant FROM turns t
            WHERE t.owner=? AND t.conversation=? AND t.generation=? AND t.assistant IS NOT NULL
            AND t.id>? AND t.id<? AND NOT EXISTS
            (SELECT 1 FROM l32_transfer_receipts r WHERE r.owner=t.owner AND r.turn_id=t.id)
            ORDER BY t.id LIMIT ?""",(owner,conv,gen,c["watermark"],end["id"],BATCH)).fetchall()
        if not rows:
            return None
        sha = auto_memory.archive_digest(rows)
        db.execute("INSERT OR IGNORE INTO archived_memory_sources VALUES (?,?,?,?,?)",
                   (owner,conv,gen,sha,json.dumps([r["id"] for r in rows])))
        return dict(conversation=conv,generation=gen,source_sha=sha,
                    settings_revision=c["revision"],mode=MODE,count=len(rows))

def verified(db,owner,epoch,s):
    c = auto_memory.setting(db,owner)
    if not c or not c["enabled"] or (c["grant_epoch"],c["revision"]) != (epoch,s["settings_revision"]):
        raise PermissionError("rollover authorization changed")
    conv,gen=s["conversation"],s["generation"]
    session=db.execute("SELECT generation FROM sessions WHERE owner=? AND conversation=?",(owner,conv)).fetchone()
    if not session or session["generation"]!=gen:
        raise PermissionError("rollover generation changed")
    entry=db.execute("""SELECT turn_ids FROM archived_memory_sources WHERE owner=? AND conversation=?
        AND generation=? AND source_sha=?""",(owner,conv,gen,s["source_sha"])).fetchone()
    if not entry:
        raise PermissionError("rollover source missing")
    ids=json.loads(entry["turn_ids"])
    end=boundary(db,owner,conv,gen)
    if not end or not 1<=len(ids)<=BATCH or len(ids)!=s["count"] or any(type(i)is not int or not c["watermark"]<i<end["id"] for i in ids):
        raise PermissionError("rollover outside archived window")
    marks=",".join("?" for _ in ids)
    rows=db.execute(f"""SELECT id,user,assistant FROM turns WHERE owner=? AND conversation=?
        AND generation=? AND assistant IS NOT NULL AND id IN ({marks}) ORDER BY id""",(owner,conv,gen,*ids)).fetchall()
    if [r["id"] for r in rows]!=ids or auto_memory.archive_digest(rows)!=s["source_sha"]:
        raise PermissionError("rollover evidence changed")
    return rows

def record(s,row):
    identity=json.dumps([MODE,s["conversation"],s["generation"],row["id"]])
    path="digest/auto-"+hashlib.sha256(identity.encode()).hexdigest()[:32]+".md"
    text="# 自动转存对话（原文资料）\n\n"+json.dumps(dict(conversation=s["conversation"],generation=s["generation"],
        turn_id=row["id"],user=row["user"],assistant=row["assistant"]),ensure_ascii=False,indent=2)+"\n"
    if len(text.encode())>65536:
        raise ValueError("rollover exceeds document boundary")
    return path,text,hashlib.sha256(text.encode()).hexdigest()

def safe_path(root,rel):
    p=root/rel
    if not p.resolve().is_relative_to(root.resolve()) or any(x.is_symlink() for x in [p,*p.parents] if x==root or root in x.parents):
        raise PermissionError("invalid rollover path")
    return p

def already_stored(root,path,rev):
    p=safe_path(root,"workspace/"+path)
    if p.is_file() and p.stat().st_size<=65536 and hashlib.sha256(p.read_bytes()).hexdigest()==rev:
        return True
    hist=safe_path(root,"private-history/"+hashlib.sha256(path.encode()).hexdigest())
    if hist.exists():
        for f in hist.glob("*.json"):
            if f.is_symlink() or not f.is_file() or f.stat().st_size>262144:
                raise PermissionError("invalid rollover history")
            d=json.loads(f.read_text())
            if d.get("path")==path and d.get("sha256")==rev and hashlib.sha256(d["content"].encode()).hexdigest()==rev:
                return True
        raise PermissionError("unconfirmed rollover history")
    if p.exists():
        raise PermissionError("rollover destination conflict")
    return False

def run(queue,owner,job_id,attempt,permit,root,tool_call):
    from auto_memory_job import receipt,transition
    root=Path(root)
    state=queue.data(job_id)
    s=state["auto_memory"]
    job=queue.job(owner,job_id)
    cursor=state.get("transfer_cursor",0)
    if job["scope"]!="write" or permit["scope"]!="write" or s.get("mode")!=MODE or type(cursor)is not int or not 0<=cursor<s["count"]<=BATCH:
        raise PermissionError("invalid rollover task")
    more=cursor+1<s["count"]
    due=state.get("maintenance_due")
    def effect():
        with closing(auto_memory.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            ledger(db)
            row=verified(db,owner,job["epoch"],s)[cursor]
            path,text,rev=record(s,row)
            saved=db.execute("SELECT path,revision FROM l32_transfer_receipts WHERE owner=? AND turn_id=?",(owner,row["id"])).fetchone()
            if saved and (saved["path"],saved["revision"])!=(path,rev):
                raise PermissionError("rollover receipt mismatch")
            changed=False
            if not saved:
                if not already_stored(root,path,rev):
                    if time.time()>=permit["expires"]:
                        raise PermissionError("rollover permit expired")
                    out=receipt(tool_call(root,{"name":"memory_create","args":{"path":path,"expected_revision":"missing","content":text}},permit["expires"]),path)
                    if out["revision"]!=rev or time.time()>=permit["expires"]:
                        raise TimeoutError("rollover effect unconfirmed")
                    changed=True
                    state.setdefault("effects",[]).append({k:out[k] for k in ("path","revision","previous_version") if k in out})
                db.execute("INSERT INTO l32_transfer_receipts VALUES (?,?,?,?)",(owner,row["id"],path,rev))
        state["transfer_cursor"]=cursor+1
        if more:
            transition(queue,job_id,state,next_stage="auto_extract")
        elif due:
            state.update(maintenance_turn=due["turn_id"],maintenance_revision=due["settings_revision"])
            transition(queue,job_id,state,next_stage="maintenance_plan")
        else:
            transition(queue,job_id,state,outcome="transferred")
        return {"l32_transfer":"created" if changed else "already_transferred","turn_id":row["id"]}
    queue.commit(owner,job_id,attempt,permit,effect,final=not more and not due)



def episodic_documents(root):
    """Measure the complete L3.2 layer independently of review-payload limits."""
    from memory_layer_policy import EPISODIC_FILENAME
    root=Path(root)
    digest=safe_path(root,"workspace/digest")
    for p in sorted(digest.glob("auto-*.md")):
        if not EPISODIC_FILENAME.fullmatch(p.name):
            continue
        p=safe_path(root,"workspace/digest/"+p.name)
        if not p.is_file() or p.stat().st_size>65536:
            raise ValueError("invalid episodic document")
        yield p.name,p.read_text(encoding="utf-8")


def maintenance_corpus(root, *, max_documents=18):
    """Select a bounded batch; an oversized layer must not disable maintenance."""
    if type(max_documents) is not int or not 1 <= max_documents <= 18:
        raise ValueError("invalid maintenance document budget")
    docs=list(episodic_documents(root))
    selected={}
    for name,text in sorted(docs,key=lambda item:(-len(item[1].encode()),item[0])):
        trial={**selected,name:text}
        if len(trial)<=max_documents and len(json.dumps(trial,ensure_ascii=False).encode())<=18000:
            selected=trial
    return selected if selected or not docs else None

def qwen_recent(db, owner, snapshot, watermark):
    """Recent completed turns eligible for Qwen, independently of the DS reserve."""
    protected=[r for r in snapshot["protected"] if r["id"]>watermark]
    if not protected:return []
    table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l32_transfer_receipts'").fetchone()
    if not table:return protected
    return [r for r in protected if not db.execute(
        "SELECT 1 FROM l32_transfer_receipts WHERE owner=? AND turn_id=?",
        (owner,r["id"])).fetchone()]


def batch_documents(db, owner, conversation, epoch, revision, existing, *, max_documents=18, max_bytes=18000, through=None):
    """Expose unprocessed L3.1 turns, including the DS reserve, as virtual sources."""
    c=auto_memory.setting(db,owner)
    if not c or not c["enabled"] or (c["grant_epoch"],c["revision"])!=(epoch,revision):
        raise PermissionError("batch settings changed")
    import context_store
    s=context_store.l31_batch_snapshot(db,owner,conversation,watermark=c["watermark"],through=through)
    docs={}
    raw={}
    def fits(name,text):
        return (len(docs)<max_documents and len(json.dumps({**docs,name:text},ensure_ascii=False).encode())<=max_bytes)
    # Process old raw turns in order. Do not skip an oversized older source to
    # claim that a later batch was a complete rollover.
    recent=qwen_recent(db,owner,s,c["watermark"])
    for row in s["pending"]+recent:
        path,text,rev=record(dict(conversation=conversation,generation=s["generation"]),row)
        name=path.removeprefix("digest/")
        if name in existing:
            raise PermissionError("unconfirmed raw source collision")
        if not fits(name,text):break
        docs[name]=text
        raw[name]={"conversation":conversation,"generation":s["generation"],"turn_id":row["id"],"sha256":rev}
    for name,text in sorted(existing.items(),key=lambda item:(-len(item[1].encode()),item[0])):
        if fits(name,text):docs[name]=text
    return docs,raw,recent


def verify_batch_documents(db,owner,epoch,revision,raw,docs):
    """Check exact unprocessed archived sources; DS visibility is independent."""
    c=auto_memory.setting(db,owner)
    if not c or not c["enabled"] or (c["grant_epoch"],c["revision"])!=(epoch,revision):
        raise PermissionError("batch settings changed")
    import context_store
    snapshots={}
    for name,source in raw.items():
        if set(source)!={"conversation","generation","turn_id","sha256"} or name not in docs:
            raise PermissionError("invalid raw source binding")
        conv=source["conversation"]
        if conv not in snapshots:
            snapshots[conv]=context_store.l31_batch_snapshot(db,owner,conv,watermark=c["watermark"])
        s=snapshots[conv]
        row=next((r for r in s["pending"]+qwen_recent(db,owner,s,c["watermark"]) if r["id"]==source["turn_id"]),None)
        if s["generation"]!=source["generation"] or row is None:
            raise PermissionError("batch source changed or already processed")
        path,text,rev=record(dict(conversation=conv,generation=s["generation"]),row)
        if path!="digest/"+name or rev!=source["sha256"] or text!=docs[name]:
            raise PermissionError("batch source content changed")


def confirm_batch_documents(db,owner,epoch,revision,raw,docs,*,path,summary_revision):
    """Caller must have confirmed the final guarded ReMe effect and readback.
    Write only the logical rollover receipt, never delete a raw archive row.
    Caller owns the transaction and the existing signed queue lock.
    """
    from memory_layer_policy import EPISODIC_FILENAME
    if not path.startswith("digest/") or not EPISODIC_FILENAME.fullmatch(path[7:]) or len(summary_revision)!=64:
        raise ValueError("invalid confirmed summary identity")
    verify_batch_documents(db,owner,epoch,revision,raw,docs)
    ledger(db)
    for source in raw.values():
        db.execute("INSERT INTO l32_transfer_receipts(owner,turn_id,path,revision) VALUES (?,?,?,?)",
                   (owner,source["turn_id"],path,summary_revision))



def batch_progress(db,owner,epoch,revision,turn_id):
    """Measure residual raw sources at the original trigger, not a moving cutoff."""
    c=auto_memory.setting(db,owner)
    if not c or not c["enabled"] or (c["grant_epoch"],c["revision"])!=(epoch,revision):
        raise PermissionError("batch settings changed")
    row=db.execute("SELECT conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,turn_id)).fetchone()
    if row is None:raise PermissionError("batch trigger missing")
    import context_store
    frozen=context_store.l31_batch_snapshot(db,owner,row["conversation"],watermark=c["watermark"],through=turn_id)
    current=context_store.l31_batch_snapshot(db,owner,row["conversation"],watermark=c["watermark"])
    if frozen["generation"]!=row["generation"] or current["generation"]!=row["generation"]:
        raise PermissionError("batch generation changed")
    return {"raw_remaining_at_trigger":len(frozen["pending"]),"raw_remaining_now":len(current["pending"])}


def valid_continuation(q,owner,parent,data,epoch):
    job=q.job(owner,parent);prev=q.data(parent);progress=prev.get("maintenance_progress",{})
    return bool(job["state"]=="done" and job["scope"]=="write" and job["epoch"]==epoch
        and prev.get("answer")=="partial" and progress.get("raw_committed",0)>0 and progress.get("raw_remaining_at_trigger",0)>0
        and prev.get("maintenance_turn")==data.get("maintenance_turn")
        and prev.get("maintenance_revision")==data.get("maintenance_revision")
        and prev.get("source_job")==data.get("source_job")
        and auto_memory.settings_revision(owner,epoch)==data.get("maintenance_revision"))

def admit_continuation(q,owner,epoch,expires):
    if not q.has_capacity():return
    if q.one("""SELECT 1 FROM jobs j JOIN task_data t ON j.id=t.job
      WHERE j.owner=? AND j.epoch=? AND j.state IN ('queued','running')
      AND json_type(t.state_json,'$.maintenance_turn') IS NOT NULL LIMIT 1""",owner,epoch):return
    row=q.one("""SELECT j.id FROM jobs j JOIN task_data t ON j.id=t.job
      JOIN delegated_tasks d ON d.job=j.id
      WHERE j.owner=? AND j.epoch=? AND j.state='done' AND d.expires>?
      AND json_extract(t.state_json,'$.answer')='partial'
      AND json_extract(t.state_json,'$.maintenance_progress.raw_committed')>0
      AND json_extract(t.state_json,'$.maintenance_progress.raw_remaining_at_trigger')>0
      AND NOT EXISTS(SELECT 1 FROM task_data c WHERE json_extract(c.state_json,'$.maintenance_parent')=j.id)
      ORDER BY j.rowid DESC LIMIT 1""",owner,epoch,q.clock())
    if not row:return
    parent=row["id"];old=q.data(parent)
    state={k:old[k] for k in ("source_job","maintenance_turn","maintenance_revision")}
    if not valid_continuation(q,owner,parent,state,epoch):return
    import context_store
    from contextlib import closing
    with closing(context_store.readonly()) as db:
        if not db.execute("SELECT 1 FROM maintenance_checks WHERE owner=? AND turn_id=? AND grant_epoch=? AND status='partial'",
                          (owner,state["maintenance_turn"],epoch)).fetchone():return
        progress=batch_progress(db,owner,epoch,state["maintenance_revision"],state["maintenance_turn"])
        if not progress["raw_remaining_at_trigger"]:return
    q.auth(owner,"write",epoch)
    jid=q.submit(owner,"l3-next-"+parent,"[YUEXI_L3_MAINTENANCE_V1]"+parent,"write")
    with q.tx():
        q.auth(owner,"write",epoch)
        if not valid_continuation(q,owner,parent,state,epoch):raise PermissionError("continuation authorization changed")
        if not q.one("SELECT job FROM task_data WHERE job=?",jid):
            q.save_data(jid,{**state,"kind":"maintenance_plan","maintenance_parent":parent,"calls":[],"effects":[]})
        elif q.data(jid).get("maintenance_parent")!=parent:raise PermissionError("continuation conflict")
        q.db.execute("INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)",(jid,expires))
    return jid
