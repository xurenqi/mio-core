"""Program-derived feedback for recognized current requests; never grants writes."""
import re
from write_intent import explicit_memory_write

READ_ONLY=frozenset(("search","memory_fetch","memory_history",
    "mcp__yuexi__search_l4","mcp__yuexi__notebook_read","mcp__yuexi__schedule_read"))
RESERVED="已登记自主保存请求，等待独立后台校验及写入；目前尚未确认保存。"

def guard_final(state,answer):
    chat=state.get("chat")
    if not chat:return answer
    # Never infer that a previous receipt refers to this request.
    if (state.get("effects") or state.get("autonomous_candidate") or
        state.get("cognition_candidate") or state.get("l33_candidate") or
        state.get("maintenance_requested_revision") is not None):
        return answer
    calls=state.get("calls",[])
    if any(c not in READ_ONLY for c in calls):
        return answer
    message=re.sub(r"^(?:月汐|月|Yuexi)[，,、：:\s]+","",chat.get("message","").strip(),count=1,flags=re.I)
    # This recognizes feedback scope only. It must not affect write admission.
    if explicit_memory_write(message) or RESERVED in answer:
        state["unexecuted_write_feedback"]=True
        return ("本轮仅查询了信息，没有提交新的保存或修改请求。"
                if calls else "本轮没有执行保存或修改工具，也没有登记新的后台写入任务。")
    return answer

def cancel_pending(q,owner,jid):
    """Called under the gateway transaction; preserve the last tool receipt."""
    current=q.job(owner,jid)
    if current["state"] not in ("queued","running"):
        return
    data=q.data(jid)
    at=q.clock()
    deadline=data.get("chat_deadline")
    data["cancel_diagnostic"]={"source":"gateway_cancel","at":at,"stage":data.get("kind"),
        "model_attempts":data.get("model_attempts",0),
        "deadline_elapsed":bool(isinstance(deadline,(int,float)) and at>=deadline)}
    q.save_data(jid,data)
    q.db.execute("UPDATE jobs SET state='cancelled',attempt=NULL WHERE owner=? AND id=? AND state IN ('queued','running')",(owner,jid))
