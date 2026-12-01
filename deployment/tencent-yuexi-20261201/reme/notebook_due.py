"""One-shot due notices. Only the provider payload sees the rendered data."""
import json

from queue_guard import Denied
from reme_schema import bounded
from system_clock import absolute,beijing
from task_notebook import load,status


def attach_due(q,owner,jid,attempt,permit,state,payload):
    index=state.get("context",{}).get("l33_message_index")
    original=payload["messages"]
    if type(index) is not int or not 0<=index<len(original):
        return payload
    note=original[index]
    if note["role"]!="user" or not note["content"].startswith("L3.3 月汐留给自己的历史留言"):
        return payload
    with q.tx():
        job=q.job(owner,jid)
        if job["state"]!="running" or job["attempt"]!=attempt:
            raise Denied("stale reminder dispatch")
        q.check(job,permit)
        now=q.clock()
        q.db.execute("""DELETE FROM notebook_due_receipts
            WHERE owner=? AND shown=0 AND job IN (
             SELECT j.id FROM jobs j JOIN task_data d ON d.job=j.id
             WHERE j.owner=? AND j.state='queued'
             AND json_extract(d.state_json,'$.chat_deadline')<=?)""",(owner,owner,now))
        due=[]
        for item in load(q.db,owner).tasks_context.tasks:
            when=item.metadata.get("due_at")
            if not when or status(item) not in ("pending","in_progress"):
                continue
            try: deadline=absolute(when)
            except (ValueError,OverflowError):continue
            if deadline<=now:due.append((deadline,item.id,when,item.subject))
        lines=[]
        for deadline,item,when,subject in sorted(due):
            old=q.one("SELECT job,shown FROM notebook_due_receipts WHERE owner=? AND item=? AND due=?",owner,item,when)
            if old is not None:
                if old["shown"] or old["job"]!=jid:continue
            elif state.get("model_attempts")!=1:
                continue
            line=json.dumps({"事项":subject,"到期时间（北京时间）":beijing(deadline)},ensure_ascii=False)
            suffix="\n\n【系统到期提醒】\n"+"\n".join([*lines,line])
            suffix+="\n是否处理由你自主决定。\n本系统提醒仅在本轮显示，下轮对话自动消失，不自动存入 L3.2，不属于 L3.3 自主留言，不参与 L4 留言归档。"
            messages=list(original);messages[index]={**note,"content":note["content"]+suffix}
            candidate={**payload,"messages":messages}
            try:bounded(candidate)
            except ValueError:break
            if old is None:
                q.db.execute("INSERT INTO notebook_due_receipts(owner,item,due,job) VALUES (?,?,?,?)",(owner,item,when,jid))
            payload=candidate
            lines.append(line)
            if len(lines)==6:break
        q.check(job,permit)
        return payload
