"""Durable reminder firing through the existing signed task queue.
No autonomous signing, model calls, arbitrary tool execution, or external delivery.
"""
import hashlib,json
from queue_guard import Denied
from system_clock import absolute,stamp
import task_schedule as schedule

QUESTION="[YUEXI_SCHEDULE_TICK_V1]"
EVENTS="[YUEXI_SCHEDULE_EVENTS_V1]"

def snapshot(record):
    return hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def event_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS notebook_schedule_events(
      owner TEXT NOT NULL,id TEXT NOT NULL,schedule_id TEXT NOT NULL,scheduled_at TEXT NOT NULL,
      record TEXT NOT NULL,PRIMARY KEY(owner,id),UNIQUE(owner,schedule_id,scheduled_at))""")

def events(db,owner,offset=0):
    if type(offset)is not int or not 0<=offset<=500:raise ValueError("invalid event offset")
    event_table(db)
    rows=db.execute("SELECT record FROM notebook_schedule_events WHERE owner=? ORDER BY scheduled_at DESC,id LIMIT 6 OFFSET ?",(owner,offset)).fetchall()
    return {"items":[json.loads(r[0]) for r in rows[:5]],"next_offset":offset+5 if len(rows)>5 else None,
            "external_delivery":False}

def acknowledge(db,owner,ident,at):
    event_table(db)
    r=db.execute("SELECT record FROM notebook_schedule_events WHERE owner=? AND id=?",(owner,ident)).fetchone()
    if not r:raise ValueError("event unavailable")
    event=json.loads(r[0])
    if not event.get("acknowledged_at"):
        event["acknowledged_at"]=stamp(at)
        db.execute("UPDATE notebook_schedule_events SET record=? WHERE owner=? AND id=?",
                   (json.dumps(event,ensure_ascii=False),owner,ident))
    return event

def due(db,owner,epoch,at):
    schedule.table(db)
    rows=[json.loads(r[0]) for r in db.execute("SELECT record FROM notebook_schedule WHERE owner=?",(owner,))]
    rows=[r for r in rows if r["status"]=="enabled" and r.get("consent_epoch")==epoch
          and absolute(r["next_at"])<=at]
    return sorted(rows,key=lambda r:(r["next_at"],r["id"]))

def submit(queue,owner,envelope):
    epoch=envelope["grant"]["epoch"]
    if envelope["question"]==EVENTS:
        if envelope["scope"]!="read":raise Denied("event read scope")
        with queue.tx():
            queue.auth(owner,"read",epoch)
            return {"state":"done",**events(queue.db,owner)}
    if envelope["question"]!=QUESTION or envelope["scope"]!="write":raise Denied("schedule trigger scope")
    with queue.tx():
        queue.auth(owner,"write",epoch)
        items=due(queue.db,owner,epoch,queue.clock())
        if not items:return {"state":"no_due"}
        blocked=0
        for r in items:
            rev=snapshot(r)
            request="schedule_"+hashlib.sha256((r["id"]+"|"+r["next_at"]+"|"+str(epoch)+"|"+rev).encode()).hexdigest()
            old=queue.one("SELECT id,state FROM jobs WHERE owner=? AND request=?",owner,request)
            if old and queue.one("SELECT job FROM task_data WHERE job=?",old["id"]):
                if old["state"] in ("queued","running"):return queue.report(owner,old["id"])
                blocked+=1
                continue
            if not old and queue.one("SELECT COUNT(*) n FROM jobs")["n"]>=512:return {"state":"capacity"}
            break
        else:
            return {"state":"blocked","blocked_count":blocked}
    job=queue.submit(owner,request,QUESTION,"write")
    with queue.tx():
        queue.auth(owner,"write",epoch)
        if queue.job(owner,job)["epoch"]!=epoch:raise Denied("trigger grant changed")
        if not queue.one("SELECT job FROM task_data WHERE job=?",job):
            queue.save_data(job,{"kind":"schedule_fire","schedule_id":r["id"],"scheduled_at":r["next_at"],
                                  "schedule_revision":rev,"calls":[],"effects":[]})
    return queue.report(owner,job)

def run(queue,owner,job,attempt,permit):
    def effect():
        data=queue.data(job);row=queue.job(owner,job)
        if row["scope"]!="write" or row["question"]!=QUESTION or data["kind"]!="schedule_fire":
            raise Denied("not a schedule trigger")
        at=queue.clock()
        if at>=permit["expires"]:raise Denied("expired trigger")
        schedule.table(queue.db);event_table(queue.db)
        r=schedule.get(queue.db,owner,data["schedule_id"])
        if (r["status"]!="enabled" or r.get("consent_epoch")!=row["epoch"] or
            r["next_at"]!=data["scheduled_at"] or snapshot(r)!=data["schedule_revision"] or
            absolute(r["next_at"])>at):
            data.update(kind="complete",answer="schedule_changed",effects=[])
            queue.save_data(job,data)
            return {"state":"skipped","reason":"schedule_changed"}
        ident=hashlib.sha256((r["id"]+"|"+r["next_at"]).encode()).hexdigest()[:32]
        existing=queue.db.execute("SELECT record FROM notebook_schedule_events WHERE owner=? AND id=?",(owner,ident)).fetchone()
        if existing:raise Denied("occurrence already fired")
        event=dict(id=ident,schedule_id=r["id"],task_id=r.get("task_id"),
                   subject=r["subject"],description=r["description"],scheduled_at=r["next_at"],
                   fired_at=stamp(at),acknowledged_at=None,external_delivery=False)
        if r.get("cron"):
            r["next_at"]=schedule.next_cron(r["cron"],r["timezone"],at)
        else:r["status"]="completed"
        r["last_fired_at"]=event["fired_at"];r["updated_at"]=event["fired_at"];r["revision"]=r.get("revision",0)+1
        queue.db.execute("INSERT INTO notebook_schedule_events VALUES (?,?,?,?,?)",
                         (owner,ident,event["schedule_id"],event["scheduled_at"],json.dumps(event,ensure_ascii=False)))
        queue.db.execute("UPDATE notebook_schedule SET record=? WHERE owner=? AND id=?",
                         (json.dumps(r,ensure_ascii=False),owner,r["id"]))
        if queue.clock()>=permit["expires"]:raise Denied("trigger confirmation after expiry")
        data.update(kind="complete",answer="reminder_event_created",effects=[event])
        queue.save_data(job,data)
        return {"state":"fired","event_id":ident,"scheduled_at":event["scheduled_at"]}
    return queue.commit(owner,job,attempt,permit,effect,final=True)

