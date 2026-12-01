"""Bounded L4 evidence lookup within the existing signed task state."""
import json,hashlib,sqlite3
from contextlib import closing
import context_store
from l4_native_modes import date_bounds
from jsonschema import Draft202012Validator
from queue_guard import digest


MAX_SEARCHES=3
KEY="maintenance_l4"

def validate_context(c):
    if (not isinstance(c,dict) or set(c)!={"binding","results","pending","ceiling","snapshot"}
        or (c["snapshot"] is not None and (not isinstance(c["snapshot"],str) or len(c["snapshot"])!=64))
        or (c["ceiling"] is None)!=(c["snapshot"] is None)
        or not isinstance(c["binding"],str) or not isinstance(c["results"],list)
        or len(c["results"])>MAX_SEARCHES
        or len(json.dumps(c,ensure_ascii=False).encode())>40000
        or (c["ceiling"] is not None and (type(c["ceiling"]) is not int or c["ceiling"]<0))):
        raise ValueError("invalid_l4_context")
    return c

def get(state,documents,l2,notebook,l31,revision):
    binding=digest([documents,l2,notebook,l31,revision])
    c=state.get(KEY)
    if c is None:
        c={"binding":binding,"results":[],"pending":None,"ceiling":None,"snapshot":None}
    validate_context(c)
    if c["binding"]!=binding:
        raise ValueError("maintenance_reference_changed")
    return c

def requested(decision,c):
    from l4_read_mcp import validate,KEYS
    validate_context(c)
    if c["pending"] is not None or len(c["results"])>=MAX_SEARCHES or decision.get("action")!="search" or set(decision)-KEYS-{"action","call_id"}:
        raise ValueError("l4_lookup_limit_or_contract")
    r=validate({k:v for k,v in decision.items() if k not in ("action","call_id")})
    cid=decision.get("call_id")
    if cid is not None:
        import re
        if not isinstance(cid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",cid) or any(x.get("call_id")==cid for x in c["results"]):
            raise ValueError("invalid_l4_call_id")
        r["call_id"]=cid
    if r["operation"]=="rank" and not any(x.get("operation")=="search" and x.get("search_id")==r["search_id"] for x in c["results"]):
        raise ValueError("unknown_search_snapshot")
    if any(x.get("_request")=={k:v for k,v in r.items() if k!="call_id"} for x in c["results"]):
        raise ValueError("repeated_l4_request")
    return r

def stage(state,c,request):
    c=dict(validate_context(c))
    c["pending"]=requested({"action":"search",**request},c)
    state[KEY]=c
    return state

def snapshot(owner,ceiling=None):
    """Fingerprint the completed ID set under the original archive ceiling.
    A previously incomplete turn completing below the ceiling invalidates a paged lookup.
    """
    path=(context_store.ROOT/"context.sqlite").resolve()
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if ceiling is None:
            ceiling=db.execute("SELECT coalesce(max(id),0) FROM l4_records WHERE owner=? AND assistant IS NOT NULL",(owner,)).fetchone()[0]
        h=hashlib.sha256()
        for (k,) in db.execute("SELECT id FROM l4_records WHERE owner=? AND id<=? AND assistant IS NOT NULL ORDER BY id",(owner,ceiling)):
            h.update(str(k).encode()+b",")
        return ceiling,h.hexdigest()

def settings_revision(owner,epoch):
    with closing(context_store.readonly()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auto_memory_settings'").fetchone():
            return None
        row=db.execute("SELECT enabled,grant_epoch,revision FROM auto_memory_settings WHERE owner=?",(owner,)).fetchone()
        return row["revision"] if row and row["enabled"] and row["grant_epoch"]==epoch else None

def advance(queue,owner,jid,attempt,permit,state):
    """One MCP query under the existing separately signed queue step."""
    def effect():
        c=validate_context(state[KEY])
        req=c["pending"]
        if not req or len(c["results"])>=MAX_SEARCHES:
            raise ValueError("invalid_l4_lookup_step")
        if queue.data(jid)!=state:raise ValueError("l4_task_context_changed")
        revision=state.get("maintenance_revision")
        if revision is not None and settings_revision(owner,permit["epoch"])!=revision:
            raise PermissionError("maintenance_settings_changed")
        from l4_host import require
        host=require()
        schema=host.discover(owner)
        if schema["function"]["name"]!="search_l4":raise PermissionError("invalid_l4_tool")
        args={k:v for k,v in req.items() if k!="call_id"}
        Draft202012Validator(schema["function"]["parameters"]).validate(args)
        ceiling,mark=snapshot(owner,c["ceiling"])
        if c["snapshot"] is not None and c["snapshot"]!=mark:raise ValueError("l4_snapshot_changed")
        result=host.search(owner,args,ceiling,permit["expires"],history=c["results"])
        queue.check(queue.job(owner,jid),permit)
        if snapshot(owner,ceiling)!=(ceiling,mark) or result["ceiling"]!=ceiling:raise ValueError("l4_snapshot_changed")
        if revision is not None and settings_revision(owner,permit["epoch"])!=revision:
            raise PermissionError("maintenance_settings_changed")
        c["ceiling"]=ceiling;c["snapshot"]=mark
        result["_request"]=args
        c["results"].append(dict(result,call_id=req["call_id"]) if "call_id" in req else result)
        c["pending"]=None
        validate_context(c)
        queue.save_data(jid,state)
        return {"maintenance_l4":"lookup_complete","count":len(result["results"]),"remaining":MAX_SEARCHES-len(c["results"])}
    return queue.commit(owner,jid,attempt,permit,effect)

def clear(state):
    state.pop(KEY,None)
