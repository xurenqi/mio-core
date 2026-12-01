"""v38 context integration on the existing chat/task bridge."""
from pathlib import Path
import json,time
import agent
import context_store as store
import context_runtime as context
from write_intent import explicit_memory_write
DATABASE=Path('/var/lib/mio-yuexi/tasks.db')
PREFIX='[REME_CHAT_V1]\n'
def analysis(answer):
 try:return json.loads(answer).get('analysis',answer)
 except (ValueError,AttributeError):return answer
def initialize(q,owner,jid,question):
 if not question.startswith(PREFIX):return
 state=q.data(jid)
 if state.get('chat'):return
 args=json.loads(question[len(PREFIX):]);now=int(time.time())
 agent.validated({'owner':owner,'timestamp':now,'request':args},now)
 if args['operation']!='chat':raise ValueError('chat only')
 write_allowed=q.job(owner,jid)['scope']=='write'
 if write_allowed and not explicit_memory_write(args['message']):raise PermissionError('explicit memory request required')
 with agent.connect(DATABASE) as db:
  replay,_=agent.admit(db,owner,args,now)
  legacy=list(db.execute("SELECT request_key,message,answer,created FROM tasks WHERE owner=? AND conversation=? AND operation='chat' AND state='done' AND message IS NOT NULL AND answer IS NOT NULL ORDER BY created,rowid",(owner,args['conversation_id'])))
 for r in legacy:store.append(owner,args['conversation_id'],r['request_key'],r['message'],str(analysis(r['answer'])),r['created'])
 state.update(chat={'request_key':args['request_key'],'conversation':args['conversation_id'],'write_allowed':write_allowed},chat_deadline=time.time()+(120 if write_allowed else 90))
 if replay:
  if replay['state']=='done' and replay['answer']:
   state.update(kind='complete',answer=str(analysis(replay['answer'])))
   q.db.execute("UPDATE jobs SET state='done' WHERE id=?",(jid,))
  else:q.db.execute("UPDATE jobs SET state='uncertain' WHERE id=?",(jid,))
 else:
  store.append(owner,args['conversation_id'],args['request_key'],args['message'],None)
  context.initialize(state,owner,args['conversation_id'],args['message'],q.job(owner,jid)['epoch'])
 q.save_data(jid,state)
def sync(q,owner,jid):
 r=q.report(owner,jid);s=q.data(jid);chat=s.get('chat')
 if chat and q.one('SELECT job FROM delegated_tasks WHERE job=? AND expires>?',jid,q.clock()):
  r['delegated_chat']=True
 if chat and store.request_archived(owner,chat['request_key']):
  r['auto_memory_ready']=False
  return r
 if chat and r['state']=='done' and s.get('auto_memory'):r['auto_memory_ready']=True
 if s.get('context'):r['context_status']=s['context']['status'];r['summary_calls']=s['context'].get('summary_calls',0)
 if chat and r['state'] not in ('queued','running'):
  status='done' if r['state']=='done' else 'uncertain'
  answer=json.dumps({'analysis':r['answer'],'finish_reason':'stop'},ensure_ascii=False) if status=='done' else None
  with agent.connect(DATABASE) as db:
   db.execute("UPDATE tasks SET state=?,answer=?,message=CASE WHEN ?='done' THEN message ELSE NULL END WHERE owner=? AND request_key=? AND state='running'",(status,answer,status,owner,chat['request_key']))
   row=db.execute('SELECT message FROM tasks WHERE owner=? AND request_key=?',(owner,chat['request_key'])).fetchone()
  if status=='done' and row and row['message'] is not None:
   store.append(owner,chat['conversation'],chat['request_key'],row['message'],r['answer'])
   from l4_host import notify
   notify(owner)
  if status=='done' and row and row['message'] is not None:
   from sqlite3 import Error as StorageError
   from queue_guard import Denied
   from memory_layers import after_chat
   from reme_runtime import owner_root
   if s.get('l32_used') and not s.get('l32_usage_recorded'):
    try:
     from auto_memory import settings_revision
     from l32_citations import commit
     with q.tx():
      job=q.job(owner,jid);q.auth(owner,'read',job['epoch'])
      latest=q.data(jid)
      if job['state']=='done' and not latest.get('l32_usage_recorded'):
       latest['l32_used_count']=commit(owner,owner_root(owner),latest,settings_revision(owner,job['epoch']),job['epoch'])
       latest['l32_usage_recorded']=True
       q.save_data(jid,latest)
    except (Denied,StorageError,PermissionError,ValueError,OSError,TypeError,KeyError) as exc:
     print('L3.2 citation metadata not updated: '+type(exc).__name__)
   due=None
   try:
    due=after_chat(q,owner,q.job(owner,jid),chat['request_key'],owner_root(owner),
                   requested_revision=s.get('maintenance_requested_revision'))
   except (Denied,StorageError,PermissionError,ValueError,OSError):pass
   try:
    with q.tx():
     job=q.job(owner,jid);q.auth(owner,'read',job['epoch'])
     latest=q.data(jid)
     if latest.get('cognition_candidate') or latest.get('maintenance_candidate'):
      r['auto_memory_ready']=True
     else:
      if due:
       from auto_memory import settings_revision
       due['settings_revision']=settings_revision(owner,job['epoch'])
       latest['maintenance_due']=due
      if latest.get('maintenance_due') or latest.get('auto_memory'):
       q.save_data(jid,latest);r['auto_memory_ready']=True
   except (Denied,StorageError,PermissionError,ValueError,OSError):pass
 return r
