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
