"""Self-note proposal and delegated commit; no user write endpoint."""
import json,os
from contextlib import closing
import context_store
NAME="mcp__yuexi__self_note"
SCHEMA={"type":"function","function":{"name":NAME,"description":"Leave or replace your own L3.3 note for future conversations. Empty content clears it. Supply the current revision. Old versions enter L4. A request receipt is not a commit receipt.","parameters":{"type":"object","properties":{"content":{"type":"string"},"expected_revision":{"type":"integer","minimum":0}},"required":["content","expected_revision"],"additionalProperties":False}}}
def authorized(q,owner,jid,epoch):
    from reme_runtime import FLAG
    if os.environ.get("MIO_YUEXI_DELEGATED_TASKS")!="1" or FLAG.read_text().strip()!="formal-write":return False
    return bool(q.one("""SELECT 1 FROM delegated_owners d JOIN jobs j ON j.owner=d.owner JOIN grants g ON g.owner=d.owner AND g.epoch=d.epoch
        WHERE j.id=? AND j.owner=? AND j.epoch=? AND d.epoch=j.epoch AND g.active=1 AND g.scope='write'
        AND d.expires>? AND g.expires>? AND j.rowid>d.start_row""",jid,owner,epoch,q.clock(),q.clock()))
def offer(state,catalog):
    if state.get("chat") and not state.get("idle_cognition") and NAME not in state.get("calls",[]) and type(state.get("context",{}).get("l33_revision")) is int:catalog.append(SCHEMA)
def stage(q,owner,jid,attempt,permit):
    def effect():
        state=q.data(jid);job=q.job(owner,jid);call=state.get("pending",{});args=call.get("args",{})
        if (not state.get("chat") or state.get("idle_cognition") or call.get("name")!=NAME
            or call.get("schema")!=SCHEMA or SCHEMA not in state.get("mcp_tools",[]) or NAME in state.get("calls",[])
            or set(args)!={"content","expected_revision"} or type(args["content"]) is not str
            or type(args["expected_revision"]) is not int or args["expected_revision"]!=state.get("context",{}).get("l33_revision")
            or not authorized(q,owner,jid,job["epoch"])):raise PermissionError("self-note proposal unauthorized")
        if len(json.dumps(args,ensure_ascii=False).encode())>4000:raise ValueError("existing tool argument budget")
        state["l33_candidate"]=dict(args)
        state["messages"].append({"role":"tool","tool_call_id":call["id"],"content":json.dumps({"status":"accepted_for_background","layer":"L3.3"})})
        state["calls"].append(NAME);state.pop("pending");state["kind"]="model"
        from reme_schema import bounded
        bounded(state);q.save_data(jid,state)
        return {"tool":NAME,"status":"accepted_for_background"}
    return q.commit(owner,jid,attempt,permit,effect)
def admit_pending(q,owner,epoch,expires):
    if not q.has_capacity():return
    row=q.one("""SELECT j.id FROM jobs j JOIN task_data t ON t.job=j.id WHERE j.owner=? AND j.epoch=? AND j.state='done'
        AND json_type(t.state_json,'$.l33_candidate')='object'
        AND NOT EXISTS(SELECT 1 FROM task_data c WHERE json_extract(c.state_json,'$.l33_source_job')=j.id)
        ORDER BY j.rowid LIMIT 1""",owner,epoch)
    if not row:return
    source=row["id"]
    if not authorized(q,owner,source,epoch):return
    q.auth(owner,"write",epoch);state=q.data(source)
    if not state.get("chat") or NAME not in state.get("calls",[]):raise PermissionError("invalid note source")
    jid=q.submit(owner,"l33-note-"+source,"[YUEXI_L33_SELF_NOTE_V1]"+source,"write")
    with q.tx():
        q.auth(owner,"write",epoch)
        if not authorized(q,owner,source,epoch):raise PermissionError("note delegation changed")
        if not q.one("SELECT job FROM task_data WHERE job=?",jid):
            q.save_data(jid,{"kind":"l33_commit","l33_source_job":source,"l33_candidate":state["l33_candidate"],"calls":[],"effects":[]})
        elif q.data(jid).get("l33_source_job")!=source:raise PermissionError("note task conflict")
        q.db.execute("INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)",(jid,expires))
    return jid
def run_commit(q,owner,jid,attempt,permit):
    def effect():
        state=q.data(jid);job=q.job(owner,jid);source=state["l33_source_job"]
        old=q.job(owner,source);src=q.data(source);candidate=state["l33_candidate"]
        if (job["scope"]!="write" or permit["scope"]!="write" or old["state"]!="done" or old["epoch"]!=job["epoch"]
            or not src.get("chat") or NAME not in src.get("calls",[]) or candidate!=src.get("l33_candidate")
            or not authorized(q,owner,source,job["epoch"]) or not q.one("SELECT job FROM delegated_tasks WHERE job=? AND expires>?",jid,q.clock())):
            raise PermissionError("note commit unauthorized")
        q.auth(owner,"write",job["epoch"])
        with closing(context_store.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if q.clock()>=permit["expires"]:raise PermissionError("note permit expired")
            receipt=context_store.l33_replace(db,owner,candidate["content"],candidate["expected_revision"],source)
            if q.clock()>=permit["expires"]:raise PermissionError("note permit expired")
        state.update(kind="complete",answer="changed" if receipt["changed"] else "unchanged",l33_receipt=receipt)
        state["effects"].append({"layer":"L3.3",**receipt});state.pop("l33_candidate",None);q.save_data(jid,state)
        return {"layer":"L3.3",**receipt}
    receipt=q.commit(owner,jid,attempt,permit,effect,final=True)
    if receipt.get("archived_id") is not None:
        from l4_host import notify
        notify(owner)
    return receipt


def prior_state(q,owner,jid,epoch):
    """Only a completed earlier chat with a validated note proposal can delay a new chat."""
    rows=q.db.execute("""SELECT src.id AS source,child.state AS child_state
      FROM jobs src JOIN task_data s ON s.job=src.id
      LEFT JOIN task_data c ON json_extract(c.state_json,'$.l33_source_job')=src.id
      LEFT JOIN jobs child ON child.id=c.job AND child.owner=src.owner AND child.epoch=src.epoch
      WHERE src.owner=? AND src.epoch=? AND src.state='done'
        AND src.rowid<(SELECT rowid FROM jobs WHERE id=? AND owner=?)
        AND json_type(s.state_json,'$.l33_candidate')='object' ORDER BY src.rowid DESC""",
      (owner,epoch,jid,owner)).fetchall()
    if any(r["child_state"] in (None,"queued","running") and authorized(q,owner,r["source"],epoch) for r in rows):
        return "waiting"
    if rows and rows[0]["child_state"]!="done":
        return "previous_unconfirmed"
    return "ready"


def before_first_model(q,owner,jid,attempt,permit,state):
    """Refresh only the program-owned note block before first provider dispatch.
    Never expose a pending proposal as committed memory. Wait outside the queue
    transaction so the signed background worker can finish.
    """
    import time
    from cognition_context import note_message
    from reme_schema import bounded
    if not state.get("chat") or state.get("model_attempts",0) or "l33_revision" not in state.get("context",{}):
        return True
    stop=min(permit["expires"]-0.6,state["chat_deadline"]-0.6,q.clock()+3.0)
    while True:
        with q.tx():
            job=q.job(owner,jid)
            q.auth(owner,job["scope"],job["epoch"])
            if job["state"]!="running" or job["attempt"]!=attempt:raise PermissionError("chat attempt changed")
            status=prior_state(q,owner,jid,job["epoch"])
            if status!="waiting":
                with closing(context_store.readonly()) as db:
                    note=context_store.l33_read(db,owner)
                index=state["context"]["l33_message_index"]
                existing=state["messages"][index]
                if existing["role"]!="user" or not existing["content"].startswith("L3.3 月汐留给自己的历史留言（"):
                    raise PermissionError("note context binding changed")
                state["messages"][index]=note_message(note)
                state["context"]["l33_revision"]=note["revision"]
                state["l33_handoff"]=status
                bounded(state);q.save_data(jid,state)
                return True
        if q.clock()>=stop:break
        time.sleep(min(0.15,max(0.0,stop-q.clock())))
    def defer():
        latest=q.data(jid)
        latest["l33_handoff"]="waiting"
        q.save_data(jid,latest)
        return {"l33_handoff":"waiting","model_called":False}
    q.commit(owner,jid,attempt,permit,defer)
    return False
