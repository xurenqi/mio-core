"""Isolated candidate: owner-only L3.2 editing using existing ReMe revisions."""
from contextlib import closing
import time, re
import context_store
from cognition_admin import revision
from l32_recency import HEADER, entries, key, document_key
from l32_transfer import episodic_documents,safe_path
from memory_layer_policy import EPISODIC_FILENAME
from memory_change_job import snapshot_content
from auto_memory_job import receipt
from l4_evidence import MARK

def document(root,name):
    if not isinstance(name,str) or not EPISODIC_FILENAME.fullmatch(name):
        raise ValueError("invalid L3.2 document")
    p=safe_path(root,"workspace/digest/"+name)
    if not p.exists(): return None
    if not p.is_file() or p.stat().st_size>65536: raise ValueError("invalid document")
    return p.read_text(encoding="utf-8")

def bodies(text):
    parsed=entries(text) if text else None
    return {key(b) for _,b,_ in parsed} if parsed else ({document_key(text)} if text is not None else set())

def normalized(text,old):
    if not isinstance(text,str) or not text.strip(): raise ValueError("empty content")
    prior={b:d for d,b,_ in entries(old or "") or []}
    lines=text.splitlines()
    trusted=set(prior)
    if lines and lines[0]==HEADER:lines=lines[1:]
    rows=[]
    for line in lines:
        if not line.strip():continue
        m=re.fullmatch(r"- \[(?:unknown|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\] (.+)",line)
        body=m[1] if m else line.strip()
        if MARK in body and body not in trusted:raise ValueError("unverified L4 marker")
        if not body.strip() or len(body.encode())>3000:raise ValueError("invalid entry")
        rows.append("- ["+prior.get(body,"unknown")+"] "+body)
    if not rows or len(rows)>120:raise ValueError("invalid entries")
    out=HEADER+"\n\n"+"\n".join(dict.fromkeys(rows))+"\n"
    if len(out.encode())>12000:raise ValueError("document exceeds maintenance limit")
    return out

def dispatch(q,owner,epoch,root,req,expires,tool_call):
    if not q.db.in_transaction:raise RuntimeError("queue transaction required")
    if req.get("layer")!="L3.2":raise ValueError("invalid layer")
    action=req.get("action")
    fields={"list":{"after"},"read":{"name","offset"},"history":{"name"},
            "create":{"name","content"},"replace":{"name","content"},"discard":{"name"},
            "edit_entry":{"name","index","content"},"append_entry":{"name","content"},"delete_entry":{"name","index"},
            "restore":{"name","version"}}
    if action not in fields:raise ValueError("invalid action")
    read=action in ("list","read","history")
    if set(req)!={"layer","action"}|fields[action]|(set() if read else {"expected_revision"}):raise ValueError("invalid fields")
    q.auth(owner,"read" if read else "write",epoch)
    if time.time()>=expires:raise PermissionError("expired")
    if action=="list":
        after=req["after"]
        if after is not None and (not isinstance(after,str) or not EPISODIC_FILENAME.fullmatch(after)):raise ValueError("invalid cursor")
        rows=[]
        for n,t in episodic_documents(root):
            if after is None or n>after:
                rows.append({"name":n,"revision":revision(t),"characters":len(t)})
                if len(rows)>10:break
        return {"state":"done","documents":rows[:10],"next_after":rows[9]["name"] if len(rows)>10 else None}
    name=req["name"]
    old=document(root,name);rev=revision(old);path="digest/"+name
    if action=="read":
        offset=req["offset"]
        if type(offset) is not int or offset<0:raise ValueError("invalid offset")
        if old is None:return {"state":"missing","revision":rev}
        return {"state":"done","name":name,"revision":rev,"content":old[offset:offset+1200],"next_offset":offset+1200 if offset+1200<len(old) else None}
    if action=="history":
        return {"state":"done","history":tool_call(root,{"name":"memory_history","args":{"path":path}},expires)}
    if req["expected_revision"]!=rev:return {"state":"conflict","revision":rev}
    # Do not interrupt an existing task or allow a partial multi-stage consolidation.
    if q.one("SELECT 1 FROM jobs WHERE owner=? AND state IN ('queued','running') LIMIT 1",owner):
        return {"state":"busy","revision":rev}
    if action in ("replace","discard","edit_entry","append_entry","delete_entry") and old is None:return {"state":"missing","revision":rev}
    if action=="create" and old is not None:return {"state":"conflict","revision":rev}
    args={"path":path,"expected_revision":rev}
    if action in ("create","replace"):
        if action=="replace" and req["content"]==old:
            return {"state":"done","changed":False,"name":name,"revision":rev}
        new=normalized(req["content"],old);args["content"]=new
    elif action in ("edit_entry","append_entry","delete_entry"):
        parsed=entries(old)
        if not parsed:raise ValueError("legacy document requires full replacement")
        rows=[line for _,_,line in parsed]
        if action!="append_entry":
            i=req["index"]
            if type(i) is not int or not 0<=i<len(rows):raise ValueError("invalid index")
        if action=="delete_entry":
            rows.pop(i)
        else:
            content=req["content"]
            if not isinstance(content,str) or not content.strip() or "\n" in content or "\r" in content or len(content.encode())>3000:raise ValueError("invalid entry")
            if action=="edit_entry":
                if content==parsed[i][1]:return {"state":"done","changed":False,"name":name,"revision":rev}
                rows[i]="- [unknown] "+content.strip()
            else:rows.append("- [unknown] "+content.strip())
        if not rows:
            action="discard";new=None
        else:
            new=normalized(HEADER+"\n"+"\n".join(rows),old);args["content"]=new
    elif action=="restore":
        args["version"]=req["version"];new=snapshot_content(root,args)
    else:new=None
    if old==new:return {"state":"done","changed":False,"name":name,"revision":rev}
    op={"create":"memory_create","replace":"memory_update","discard":"memory_trash","restore":"memory_restore","edit_entry":"memory_update","append_entry":"memory_update","delete_entry":"memory_update"}[action]
    result=receipt(tool_call(root,{"name":op,"args":args},expires),path)
    if result["revision"]!=revision(new) or document(root,name)!=new:raise ValueError("unconfirmed edit")
    if old is not None and snapshot_content(root,{"path":path,"version":result.get("previous_version")})!=old:raise ValueError("unconfirmed history")
    # Never rewrite transfer receipts or original L4 messages. Keys still in use stay intact.
    live=set()
    for _,t in episodic_documents(root):live.update(bodies(t))
    orphan=bodies(old)-live
    if orphan:
        with closing(context_store.connect()) as db,db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l32_last_access'").fetchone():
                db.executemany("DELETE FROM l32_last_access WHERE owner=? AND entry=?",[(owner,k) for k in orphan])
    return {"state":"done","changed":True,"name":name,"revision":revision(new),"previous_version":result.get("previous_version")}
