"""Autonomous non-destructive memory proposals; never elevate chat scope."""
import hashlib,json,re
from contextlib import closing
from jsonschema import Draft202012Validator,ValidationError
import context_store
from auto_memory import settings_revision
from l33_notes import authorized as delegated
from memory_change_review import digest,stage as stage_review
from memory_layer_policy import EPISODIC_FILENAME

MEMORY="mcp__yuexi__save_memory"
NOTEBOOK="mcp__yuexi__save_notebook"
NAMES={MEMORY,NOTEBOOK}
def schema(name,description,props,required):
    return {"type":"function","function":{"name":name,"description":description,"parameters":{"type":"object","properties":props,"required":required,"additionalProperties":False}}}
def string(n):return {"type":"string","maxLength":n}
EVIDENCE={"type":"array","minItems":1,"maxItems":3,"uniqueItems":True,"items":{"type":"string","minLength":1,"maxLength":500}}
SCHEMAS=[
 schema(MEMORY,"Fact: exact quote or #id:quote. Fetch before update; create if missing. Preserve prior facts. Ends chat; review pending.",
 {"operation":{"type":"string","enum":["create","update"]},"path":{"type":"string","maxLength":120,"pattern":r"^digest/[A-Za-z0-9_-]+\.md$","description":"Example: digest/friend.md"},"content":string(1800),"expected_revision":{"type":"string","pattern":"^(missing|[a-f0-9]{64})$","description":"create=missing; update=fetched revision"},"evidence":EVIDENCE},["operation","path","content","expected_revision","evidence"]),
 schema(NOTEBOOK,"Task/agreement proposal, not durable facts. Update needs updated_at. No complete/cancel. Ends chat; write pending.",
 {"action":{"type":"string","enum":["create","update"]},"id":string(32),"subject":string(240),"description":string(1500),"expected_updated_at":string(64),"due_at":{"type":["string","null"],"maxLength":40,"description":"Optional explicit ISO timestamp with offset (Beijing +08:00); null clears. Use due dates grounded in the evidence."},"evidence":EVIDENCE},["action","evidence"])
]
def definition(name):return next(s for s in SCHEMAS if s["function"]["name"]==name)
def offered_definition(name,offered):
    current=definition(name)
    if offered==current:return current
    if name==NOTEBOOK:
        # A queued chat may have been offered the pre-due_at schema.
        current=json.loads(json.dumps(current))
        del current["function"]["parameters"]["properties"]["due_at"]
        if offered==current:return current
    raise PermissionError("autonomous schema changed")
def allowed(q,owner,jid,epoch):
    return delegated(q,owner,jid,epoch) and settings_revision(owner,epoch) is not None
def offer(state,catalog):
    if state.get("chat") and not state.get("idle_cognition") and not state.get("autonomous_candidate") and not any(n in NAMES for n in state.get("calls",[])):
        catalog.extend(SCHEMAS)
def proof(owner,chat,quotes,generation):
    with closing(context_store.readonly()) as db:
        rows=db.execute("SELECT id,user,request_key FROM turns WHERE owner=? AND conversation=? AND generation=? AND (assistant IS NOT NULL OR request_key=?) ORDER BY id DESC LIMIT 80",(owner,chat["conversation"],generation,chat["request_key"])).fetchall()
    result=[]
    for quote in quotes:
        explicit=re.fullmatch(r"#([1-9][0-9]{0,17}):(.+)",quote,re.S)
        excerpt=explicit.group(2) if explicit else quote
        matched=[r for r in rows if excerpt in r["user"]]
        if explicit:
            matched=[r for r in matched if r["id"]==int(explicit.group(1))]
        else:
            current=[r for r in matched if r["request_key"]==chat["request_key"]]
            if current:matched=current
        if len(matched)!=1:raise ValueError("evidence must uniquely identify an original user message")
        result.append({"turn_id":matched[0]["id"],"quote":matched[0]["user"],"excerpt":excerpt})
    if len(json.dumps(result,ensure_ascii=False).encode())>6000:raise ValueError("evidence budget")
    return result
def verify_source(q,owner,source,epoch,candidate):
    job=q.job(owner,source);data=q.data(source)
    if job["state"]!="done" or job["epoch"]!=epoch or data.get("autonomous_candidate")!=candidate or candidate["name"] not in data.get("calls",[]) or not allowed(q,owner,source,epoch) or settings_revision(owner,epoch)!=candidate["settings_revision"]:
        raise PermissionError("autonomous source or grant changed")
    with closing(context_store.readonly()) as db:
        session=db.execute("SELECT generation FROM sessions WHERE owner=? AND conversation=?",(owner,candidate["conversation"])).fetchone()
        if not session or session["generation"]!=candidate["generation"]:raise PermissionError("source generation changed")
        for p in candidate["evidence"]:
            row=db.execute("SELECT user FROM turns WHERE owner=? AND conversation=? AND generation=? AND id=? AND assistant IS NOT NULL",(owner,candidate["conversation"],candidate["generation"],p["turn_id"])).fetchone()
            if not row or row["user"]!=p["quote"] or p["excerpt"] not in row["user"]:raise PermissionError("evidence changed")
def validate_memory(state,args):
    path=args["path"];file=path.removeprefix("digest/")
    if not re.fullmatch(r"digest/[A-Za-z0-9_-]+\.md",path) or file=="yuexi_l2_index.md" or EPISODIC_FILENAME.fullmatch(file) or not args["content"].strip():
        raise ValueError("ordinary durable memory path required")
    if args["operation"]=="create":
        if args["expected_revision"]!="missing":raise ValueError("create revision")
    elif state.get("fetched",{}).get(path)!=args["expected_revision"] or args["expected_revision"]=="missing":
        raise ValueError("fetch exact current revision first")
def validate_notebook(q,owner,args):
    import task_notebook as n
    from system_clock import absolute
    if args.get("due_at") is not None:absolute(args["due_at"])
    state=n.load(q.db,owner)
    if args["action"]=="create":
        if set(args)-{"due_at"}!={"action","subject","description"} or not args["subject"].strip() or not args["description"].strip():raise ValueError("invalid create")
        if any(t.subject.casefold().strip()==args["subject"].casefold().strip() for t in state.tasks_context.tasks):raise ValueError("duplicate notebook subject")
    else:
        if set(args)-{"action","id","expected_updated_at","subject","description","due_at"} or not {"id","expected_updated_at"}<=set(args) or not {"subject","description","due_at"}&set(args):raise ValueError("invalid update")
        t=n.find(state,args["id"])
        if n.status(t) not in ("pending","in_progress") or n.view(t)["updated_at"]!=args["expected_updated_at"]:raise ValueError("stale or inactive notebook item")
        if "subject" in args and any(x.id!=t.id and x.subject.casefold().strip()==args["subject"].casefold().strip() for x in state.tasks_context.tasks):
            raise ValueError("duplicate notebook subject")
        return digest(t.model_dump(mode="json"))
def stage(q,owner,jid,attempt,permit):
    def effect():
        state=q.data(jid);job=q.job(owner,jid);call=state["pending"];name=call["name"]
        if not state.get("chat") or state.get("idle_cognition") or state.get("autonomous_candidate") or name not in NAMES or call.get("schema") not in state.get("mcp_tools",[]) or not allowed(q,owner,jid,job["epoch"]):raise PermissionError("autonomous proposal unauthorized")
        schema=offered_definition(name,call.get("schema"))
        try:
            Draft202012Validator(schema["function"]["parameters"]).validate(call["args"])
            args=dict(call["args"]);quotes=args.pop("evidence")
            if len(json.dumps(call["args"],ensure_ascii=False).encode())>4000:raise ValueError("argument budget")
            if name==MEMORY:validate_memory(state,args)
            else:notebook_revision=validate_notebook(q,owner,args)
            chat=state["chat"];generation=state["context"]["generation"]
            candidate={"name":name,"args":args,"conversation":chat["conversation"],"generation":generation,"settings_revision":settings_revision(owner,job["epoch"]),"evidence":proof(owner,chat,quotes,generation)}
            if name==NOTEBOOK:candidate["notebook_revision"]=notebook_revision
        except (ValueError,ValidationError,KeyError,TypeError):
            state["messages"].append({"role":"tool","tool_call_id":call["id"],"content":json.dumps({"status":"not_accepted","committed":False})})
            state["calls"].append(name);state.pop("pending")
            state.update(kind="complete",answer="这次保存请求未通过参数、原文证据或版本校验，没有写入记忆。")
            from reme_schema import bounded
            bounded(state);q.save_data(jid,state)
            return {"tool":name,"status":"not_accepted"}
        if name==MEMORY:
            from memory_revision_check import conflict
            from reme_runtime import owner_root
            if conflict(owner_root(owner),args):
                detail={"status":"revision_conflict","path":args["path"],"committed":False}
                state["messages"].append({"role":"tool","tool_call_id":call["id"],"content":json.dumps(detail)})
                state["calls"].append(name);state.pop("pending")
                state.update(kind="complete",answer="保存未执行：目标文件 "+args["path"]+" 的版本冲突。请先读取现有文件，再依据实际版本决定更新，保留原有内容。")
                from reme_schema import bounded
                bounded(state);q.save_data(jid,state)
                return {"tool":name,**detail}
        state["autonomous_candidate"]=candidate
        state["messages"].append({"role":"tool","tool_call_id":call["id"],"content":json.dumps({"status":"accepted_for_background","committed":False})})
        state["calls"].append(name);state.pop("pending");state.update(kind="complete",answer="已登记自主保存请求，等待独立后台校验及写入；目前尚未确认保存。")
        from reme_schema import bounded
        bounded(state);q.save_data(jid,state)
        return {"tool":name,"status":"accepted_for_background"}
    return q.commit(owner,jid,attempt,permit,effect,final=True)
def admit_pending(q,owner,epoch,expires):
    if not q.has_capacity():return
    rows=q.db.execute("""SELECT j.id FROM jobs j JOIN task_data t ON t.job=j.id
      WHERE j.owner=? AND j.epoch=? AND j.state='done' AND json_type(t.state_json,'$.autonomous_candidate')='object'
      AND json_type(t.state_json,'$.chat')='object'
      AND NOT EXISTS(SELECT 1 FROM task_data c WHERE json_extract(c.state_json,'$.autonomous_source')=j.id)
      ORDER BY j.rowid""",(owner,epoch)).fetchall()
    for row in rows:
        source=row["id"];candidate=q.data(source)["autonomous_candidate"]
        try:verify_source(q,owner,source,epoch,candidate)
        except PermissionError:continue
        q.auth(owner,"write",epoch)
        jid=q.submit(owner,"autonomous-save-"+source,"[YUEXI_AUTONOMOUS_SAVE_V1]"+source,"write")
        with q.tx():
            verify_source(q,owner,source,epoch,candidate)
            if not q.one("SELECT job FROM task_data WHERE job=?",jid):
                data={"kind":"autonomous_notebook_commit","autonomous_source":source,"autonomous_candidate":candidate,"calls":[],"effects":[]}
                if candidate["name"]==MEMORY:
                    args=dict(candidate["args"]);op=args.pop("operation")
                    src=json.dumps(candidate["evidence"],ensure_ascii=False)
                    proposal={"tool":"memory_"+op,"args":args,"source":src,"source_sha":digest(src),"autonomous_memory":{"source":source,"candidate_sha":digest(candidate)}}
                    stage_review(owner,jid,epoch,proposal);data.update(kind="formal_change_review",candidate_job=jid)
                q.save_data(jid,data)
            elif q.data(jid).get("autonomous_source")!=source:raise PermissionError("autonomous task conflict")
            q.db.execute("INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)",(jid,expires))
        return jid
def verify_review(q,owner,jid,epoch,proposal,data):
    candidate=data["autonomous_candidate"];source=data["autonomous_source"]
    args=dict(candidate["args"]);op=args.pop("operation")
    if candidate["name"]!=MEMORY or proposal["autonomous_memory"]!={"source":source,"candidate_sha":digest(candidate)} or proposal["tool"]!="memory_"+op or proposal["args"]!=args or json.loads(proposal["source"])!=candidate["evidence"]:raise PermissionError("autonomous binding changed")
    verify_source(q,owner,source,epoch,candidate)
    if not q.one("SELECT job FROM delegated_tasks WHERE job=? AND expires>?",jid,q.clock()):raise PermissionError("autonomous permit unavailable")
def run_notebook(q,owner,jid,attempt,permit):
    def effect():
        job=q.job(owner,jid);data=q.data(jid);candidate=data["autonomous_candidate"]
        if job["scope"]!="write" or permit["scope"]!="write" or candidate["name"]!=NOTEBOOK or not q.one("SELECT job FROM delegated_tasks WHERE job=? AND expires>?",jid,q.clock()):raise PermissionError("autonomous notebook unauthorized")
        verify_source(q,owner,data["autonomous_source"],job["epoch"],candidate)
        args=dict(candidate["args"])
        if validate_notebook(q,owner,args)!=candidate["notebook_revision"]:raise PermissionError("notebook item changed since proposal")
        args.pop("expected_updated_at",None)
        import task_notebook
        if q.clock()>=permit["expires"]:raise PermissionError("permit expired")
        result=task_notebook.write(q.db,owner,args)
        if q.clock()>=permit["expires"]:raise PermissionError("permit expired")
        data.update(kind="complete",answer="changed")
        receipt={"notebook_id":result["id"],"status":"changed"};data["effects"].append(receipt);q.save_data(jid,data)
        return receipt
    return q.commit(owner,jid,attempt,permit,effect,final=True)
