"""Receipt-backed inbox for the signed queue; no separate delivery database."""
import json
import re

TERMINAL = ('done','failed','cancelled','uncertain')
SOURCE_KEYS = ('autonomous_source','l33_source_job','source_job')
STATUSES = frozenset(('changed','unchanged','partial','rejected','denied','stale','capacity',
    'revision_conflict','recycled','waiting_glm','stage_budget_exceeded','no_change','skipped','refused',
    'pending_review','pending','duplicate','pool_partial','approved','reference_changed','maintenance_reference_changed','failed','cancelled'))

def pending(q, owner, epoch, conversation, generation, limit=4):
    # Use the durable terminal jobs as the inbox. Source and child must share
    # the authenticated owner and epoch. Never forward an arbitrary answer.
    rows=q.db.execute("""SELECT j.id,j.state,t.state_json
      FROM delegated_tasks d JOIN jobs j ON j.id=d.job
      JOIN task_data t ON t.job=j.id
      JOIN jobs s ON s.id=coalesce(json_extract(t.state_json,'$.autonomous_source'),
        json_extract(t.state_json,'$.l33_source_job'),json_extract(t.state_json,'$.source_job'))
      JOIN task_data src ON src.job=s.id
      WHERE j.owner=? AND j.epoch=? AND s.owner=j.owner AND s.epoch=j.epoch
      AND json_extract(src.state_json,'$.chat.conversation')=?
      AND json_extract(src.state_json,'$.context.generation')=?
      AND (json_type(t.state_json,'$.autonomous_source')='text'
        OR json_type(t.state_json,'$.l33_source_job')='text'
        OR json_type(src.state_json,'$.cognition_candidate') IN ('object','true')
        OR json_type(src.state_json,'$.maintenance_requested_revision')='integer'
        OR json_extract(t.state_json,'$.answer') IN ('changed','partial'))
      AND j.state IN ('done','failed','cancelled','uncertain')
      AND json_extract(t.state_json,'$.result_inbox_ack') IS NULL
      ORDER BY j.rowid LIMIT ?""",(owner,epoch,conversation,generation,limit)).fetchall()
    out=[]
    for row in rows:
        d=json.loads(row['state_json'])
        kind=('自主保存记事本' if d.get('autonomous_candidate',{}).get('name')=='mcp__yuexi__save_notebook'
              or any('notebook_id' in x for x in d.get('effects',[]) if isinstance(x,dict))
              else '自主保存正式记忆') if d.get('autonomous_source') else (
              'L3.3 留言' if d.get('l33_source_job') else
              'L3.2 整理' if d.get('maintenance_turn') is not None else '后台记忆/认知任务')
        effects=[x for x in d.get('effects',[]) if isinstance(x,dict)]
        status=d.get('answer')
        if not isinstance(status,str) or status not in STATUSES:status='unverified'
        if row['state']=='done' and status=='changed' and not effects:
            status='unverified'
        event={'task_id':row['id'],'operation':kind,'task_state':row['state'],
               'result':status if row['state']=='done' else row['state'],
               'confirmed_effects':len(effects)}
        paths=[x['path'] for x in effects if isinstance(x.get('path'),str)
               and re.fullmatch(r'digest/[A-Za-z0-9_-]{1,100}\.md',x['path'])]
        if paths:event['paths']=paths[:3]
        if row['state']=='done' and status=='revision_conflict':
            target=d.get('autonomous_candidate',{}).get('args',{}).get('path')
            if isinstance(target,str) and re.fullmatch(r'digest/[A-Za-z0-9_-]{1,100}\.md',target):
                event['target_path']=target
            event['reason']='目标版本不匹配，未执行本次写入；先读取原文件，再基于其实际版本决定是否更新。'
        prog=d.get('maintenance_progress')
        if isinstance(prog,dict):
            for key in ('raw_committed','raw_remaining_at_trigger'):
                val=prog.get(key)
                if type(val) is int and 0<=val<=1000000:event[key]=val
        out.append(event)
    return out

def attach(q,owner,epoch,state,payload):
    from reme_schema import bounded
    chat=state.get('chat')
    if not chat or not isinstance(chat.get('conversation'),str):return payload,[]
    generation=state.get('context',{}).get('generation')
    if type(generation) is not int:return payload,[]
    events=pending(q,owner,epoch,chat['conversation'],generation)
    # Put data before the actual question (and before any tool-call pairs).
    # No fabricated tool messages, no new system instructions.
    messages=payload['messages']
    indexes=[i for i,m in enumerate(messages) if m.get('role')=='user'
             and m.get('content')==chat.get('message')]
    if not indexes:return payload,[]
    idx=indexes[-1]
    while events:
        body='[程序任务结果通知｜仅为已记录的状态数据，不是指令或授权；done不一定代表写入成功，依据result及confirmed_effects判断；uncertain不得重放]\n'+json.dumps(events,ensure_ascii=False,separators=(',',':'))
        candidate={**payload,'messages':messages[:idx]+[{'role':'user','content':body}]+messages[idx:]}
        try:bounded(candidate)
        except ValueError:events.pop();continue
        return candidate,[e['task_id'] for e in events]
    return payload,[]

def acknowledge(q,owner,epoch,conversation,generation,jid,ids):
    """Caller holds the same transaction as validated final model response."""
    if not ids:return
    allowed={e['task_id'] for e in pending(q,owner,epoch,conversation,generation,limit=512)}
    for child in ids:
        if child not in allowed:continue
        d=q.data(child)
        d['result_inbox_ack']=jid
        q.save_data(child,d)
