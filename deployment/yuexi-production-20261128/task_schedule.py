"""Persistent reminder definitions; croniter is the existing ReMe dependency.
No model calls, shell execution, or unsupervised wakeups from this module.
"""
import json,uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from croniter import croniter
from system_clock import now,stamp,absolute
from task_notebook import text,load,find

def table(db):
    db.execute("CREATE TABLE IF NOT EXISTS notebook_schedule(owner TEXT NOT NULL,id TEXT NOT NULL,record TEXT NOT NULL,PRIMARY KEY(owner,id))")

def get(db,owner,ident):
    row=db.execute("SELECT record FROM notebook_schedule WHERE owner=? AND id=?",(owner,ident)).fetchone()
    if not row:raise ValueError("schedule not found")
    return json.loads(row[0])

def next_cron(expr,zone,base):
    if not isinstance(expr,str) or len(expr)>100 or len(expr.split())!=5 or not croniter.is_valid(expr):
        raise ValueError("five-field cron required")
    tz=ZoneInfo(zone)
    result=croniter(expr,datetime.fromtimestamp(base,tz)).get_next(datetime).timestamp()
    if result<=base:raise ValueError("nonfuture cron")
    return stamp(result)

def view(record,at):
    return {**record,"due":record["status"]=="enabled" and absolute(record["next_at"])<=at,
            "automatic_execution":False,"signed_trigger_ready":record.get("consent_epoch") is not None}

def read(db,owner,args):
    table(db)
    action=args.get("action")
    if action=="events":
        if set(args)-{"action","offset"}:raise ValueError("invalid event query")
        from schedule_trigger import events
        return events(db,owner,args.get("offset",0))
    if action=="get" and set(args)=={"action","id"}:return view(get(db,owner,args["id"]),now())
    if action not in ("list","due") or set(args)-{"action","offset"}:raise ValueError("invalid schedule read")
    off=args.get("offset",0)
    if type(off)is not int or not 0<=off<=500:raise ValueError("invalid offset")
    at=now()
    rows=[view(json.loads(r[0]),at) for r in db.execute("SELECT record FROM notebook_schedule WHERE owner=?",(owner,))]
    if action=="due":rows=[r for r in rows if r["due"]]
    rows.sort(key=lambda r:(r["next_at"],r["id"]))
    return {"items":[{k:v for k,v in row.items() if k!="description"} for row in rows[off:off+8]],"next_offset":off+8 if off+8<len(rows) else None,"automatic_execution":False}

def write(db,owner,args,*,epoch=None):
    table(db)
    action=args.get("action");at=now();moment=stamp(at)
    if action=="acknowledge_event":
        if set(args)!={"action","id"}:raise ValueError("invalid event action")
        from schedule_trigger import acknowledge
        return acknowledge(db,owner,args["id"],at)
    if action=="create":
        if set(args)-{"action","subject","description","at","cron","timezone","task_id"}:raise ValueError("invalid create")
        if db.execute("SELECT count(*) FROM notebook_schedule WHERE owner=?",(owner,)).fetchone()[0]>=500:raise ValueError("schedule capacity")
        sub=text(args.get("subject"),160);desc=text(args.get("description"),600)
        one=args.get("at");expr=args.get("cron");zone=args.get("timezone")
        if (one is None)==(expr is None):raise ValueError("exactly one at or cron")
        if one is not None:
            if zone is not None:raise ValueError("offset supplied in absolute time")
            next_at=stamp(absolute(one))
            if absolute(next_at)<=at:raise ValueError("future absolute time required")
        else:
            if not isinstance(zone,str) or not zone:raise ValueError("explicit IANA timezone required")
            next_at=next_cron(expr,zone,at)
        task_id=args.get("task_id")
        if task_id is not None:find(load(db,owner),task_id)
        record=dict(id=uuid.uuid4().hex,subject=sub,description=desc,task_id=task_id,cron=expr,timezone=zone,
                    next_at=next_at,status="enabled",created_at=moment,updated_at=moment,consent_epoch=epoch,revision=1)
    elif action in ("pause","resume","cancel","acknowledge"):
        if set(args)!={"action","id"}:raise ValueError("invalid schedule action")
        record=get(db,owner,args["id"])
        if record["status"] in ("cancelled","completed"):raise ValueError("closed schedule")
        if action=="pause":record["status"]="paused"
        elif action=="resume":
            record["status"]="enabled";record["consent_epoch"]=epoch
        elif action=="cancel":record["status"]="cancelled"
        else:
            if record["status"]!="enabled" or absolute(record["next_at"])>at:raise ValueError("not due")
            record["acknowledged_at"]=moment
            if record["cron"]:record["next_at"]=next_cron(record["cron"],record["timezone"],at)
            else:record["status"]="completed"
        record["updated_at"]=moment;record["revision"]=record.get("revision",0)+1
    else:raise ValueError("invalid schedule action")
    db.execute("INSERT INTO notebook_schedule VALUES (?,?,?) ON CONFLICT(owner,id) DO UPDATE SET record=excluded.record",(owner,record["id"],json.dumps(record,ensure_ascii=False)))
    return view(record,at)

