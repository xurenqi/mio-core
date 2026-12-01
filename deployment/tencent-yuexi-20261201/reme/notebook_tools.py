"""Thin signed-queue bridge for the two independent user-facing capabilities."""
import json,re
from jsonschema import Draft202012Validator,ValidationError
from reme_schema import bounded
import task_notebook as notebook
import task_schedule as schedule

PREFIX="mcp__yuexi__"
READ={PREFIX+"notebook_read",PREFIX+"schedule_read"}
WRITE={PREFIX+"notebook_write",PREFIX+"schedule_write"}
NAMES=READ|WRITE
def obj(props,required):
    return {"type":"object","properties":props,"required":required,"additionalProperties":False}
def enum(*values):return {"type":"string","enum":list(values)}
def string(n):return {"type":"string","maxLength":n}
def schema(name,description,props):
    return {"type":"function","function":{"name":PREFIX+name,"description":description,"parameters":obj(props,["action"])}}
SCHEMAS=[
 schema("notebook_read","Read persistent notebook for active agreements, unfinished tasks and progress: list or get by id. Separate from memory.",
    {"action":enum("list","get"),"id":string(32),"offset":{"type":"integer","minimum":0}}),
 schema("notebook_write","Modify persistent actionable agreements or unfinished tasks only on explicit user request. Do not save stable cognition or duplicate existing items; check existing records when needed. create requires subject,description; update/complete/cancel require id. due_at is absolute ISO with offset, not a reminder.",
    {"action":enum("create","update","complete","cancel"),"id":string(32),"subject":string(240),"description":string(2400),"due_at":{"type":["string","null"]},"status":enum("pending","in_progress")}),
 schema("schedule_read","Read stored reminder rules, due reminders, or durable fired events. External delivery is not enabled.",
    {"action":enum("list","get","due","events"),"id":string(32),"offset":{"type":"integer","minimum":0}}),
 schema("schedule_write","Save or change reminder rules and consent to signed due triggers. External delivery is not enabled. create requires subject,description and either future absolute at or cron with IANA timezone. pause/resume/cancel/acknowledge require id. Acknowledge only when user confirms.",
    {"action":enum("create","pause","resume","cancel","acknowledge","acknowledge_event"),"id":string(32),"subject":string(160),"description":string(600),"at":string(64),"cron":string(100),"timezone":string(64),"task_id":string(32)})
]
def intent(state,scope,name):
    if not state.get("chat") or state.get("idle_cognition"):return False
    if name in READ:return True
    if scope!="write" or not state["chat"].get("write_allowed"):return False
    current=state["chat"].get("message","")
    from write_intent import explicit_memory_write
    if not explicit_memory_write(current):return False
    # Keep existing host authorization, require the requested capability in current user message.
    return bool(re.search(r"待办|记事本|事项|任务记录|约定",current) if "notebook" in name else re.search(r"提醒|定时|周期任务",current))
# Focus only on an explicitly addressed, already-authorized request.
# Words in the task description must not choose another capability or action.
LEADING=re.compile(r"^(?:那就|那么|那)?(?:请帮我|请替我|帮我|替我|麻烦你|麻烦|请)?(?:长期|正式|永久)?(记住|记下|记入|存入|保存|存下|创建|新增|添加|设置|设定|更新|修改|完成|取消|确认|暂停|恢复)(?:[：:，,\s]*)(?:一个|一条|这个|这条|该)?(待办|记事本(?:事项)?|任务记录|事项|约定|提醒|定时(?:任务)?|周期任务)")
ACTION={
 "记住":"create","记下":"create","记入":"create","存入":"create","保存":"create","存下":"create",
 "创建":"create","新增":"create","添加":"create","设置":"create","设定":"create",
 "更新":"update","修改":"update","完成":"complete","取消":"cancel","确认":"acknowledge",
 "暂停":"pause","恢复":"resume",
}
def directed(state,scope):
    message=(state.get("chat") or {}).get("message","").strip()
    m=LEADING.match(message)
    if not m:return None
    domain="schedule" if m[2] in ("提醒","定时","定时任务","周期任务") else "notebook"
    name=PREFIX+domain+"_write"
    if not intent(state,scope,name):return None
    actions={ACTION[m[1]]}
    if domain=="schedule" and "acknowledge" in actions:actions.add("acknowledge_event")
    return domain,actions

def focused_catalog(state,scope):
    request=directed(state,scope)
    if request is None:return None
    domain,_=request
    read=PREFIX+domain+"_read";write=PREFIX+domain+"_write"
    # One mutation for a directed request; follow-up model receives its receipt.
    allowed={read}
    if write not in state.get("calls",[]):allowed.add(write)
    return [entry for entry in SCHEMAS if entry["function"]["name"] in allowed and intent(state,scope,entry["function"]["name"])]

def append(state,scope,catalog):
    for entry in SCHEMAS:
        if intent(state,scope,entry["function"]["name"]):catalog.append(entry)
def run(queue,owner,job_id,attempt,permit,state):
    pending=state["pending"];name=pending["name"]
    job=queue.job(owner,job_id)
    if name not in NAMES or not intent(state,job["scope"],name) or (name in WRITE and permit["scope"]!="write"):
        raise PermissionError("notebook or schedule scope denied")
    definition=next(s for s in SCHEMAS if s["function"]["name"]==name)
    if definition not in state.get("mcp_tools",[]):raise PermissionError("tool not offered")
    if name in WRITE:
        current_message=state["chat"].get("message","")
        action=pending["args"].get("action")
        words={"create":r"记下|记住|记入|存入|保存|存下","update":r"更新|修改|改为|改成",
               "complete":r"完成|办完","cancel":r"取消|回收|删除|撤销",
               "pause":r"暂停","resume":r"恢复","acknowledge":r"确认|已处理|已收到","acknowledge_event":r"确认|已处理|已收到"}
        directed_request=directed(state,job["scope"])
        if directed_request is not None:
            domain,actions=directed_request
            if name!=PREFIX+domain+"_write" or action not in actions or name in state.get("calls",[]):
                raise PermissionError("directed user task action required")
        elif action not in words or not re.search(words[action],current_message):
            raise PermissionError("specific user task action required")
    def effect():
        current=queue.data(job_id)
        if current.get("pending")!=pending:raise PermissionError("pending changed")
        from system_clock import now
        if now()>=permit["expires"]:raise PermissionError("permit expired")
        target=notebook if "notebook" in name else schedule
        queue.db.execute("SAVEPOINT notebook_tool")
        try:
            Draft202012Validator(definition["function"]["parameters"]).validate(pending["args"])
            if target is schedule and name in WRITE:
                result=target.write(queue.db,owner,pending["args"],epoch=job["epoch"])
            else:
                result=(target.write if name in WRITE else target.read)(queue.db,owner,pending["args"])
            if now()>=permit["expires"]:raise PermissionError("permit expired")
            out={"isError":False,"answer":json.dumps(result,ensure_ascii=False)}
            if len(out["answer"].encode())>6000:raise ValueError("result exceeds budget")
        except (ValueError,TypeError,KeyError,ValidationError) as exc:
            queue.db.execute("ROLLBACK TO notebook_tool")
            out={"isError":True,"answer":"Invalid arguments or item unavailable; no change committed."}
        except BaseException:
            queue.db.execute("ROLLBACK TO notebook_tool");raise
        finally:queue.db.execute("RELEASE notebook_tool")
        current["messages"].append({"role":"tool","tool_call_id":pending["id"],"content":json.dumps(out,ensure_ascii=False)})
        current["calls"].append(name);current.pop("pending");current["kind"]="model"
        from signed_mcp import advance_read_batch
        advance_read_batch(current)
        bounded(current);queue.save_data(job_id,current)
        return {"tool":name,"isError":out["isError"]}
    queue.commit(owner,job_id,attempt,permit,effect)

