"""v38 context integration on the existing chat/task bridge."""
from pathlib import Path
import json,time
import agent
import context_store as store
import context_runtime as context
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
 with agent.connect(DATABASE) as db:
  replay,_=agent.admit(db,owner,args,now)
  legacy=list(db.execute("SELECT request_key,message,answer,created FROM tasks WHERE owner=? AND conversation=? AND operation='chat' AND state='done' AND message IS NOT NULL AND answer IS NOT NULL ORDER BY created,rowid",(owner,args['conversation_id'])))
 for r in legacy:store.append(owner,args['conversation_id'],r['request_key'],r['message'],str(analysis(r['answer'])),r['created'])
 state.update(chat={'request_key':args['request_key'],'conversation':args['conversation_id']},chat_deadline=time.time()+25)
 if replay:
  if replay['state']=='done' and replay['answer']:
   state.update(kind='complete',answer=str(analysis(replay['answer'])))
   q.db.execute("UPDATE jobs SET state='done' WHERE id=?",(jid,))
  else:q.db.execute("UPDATE jobs SET state='uncertain' WHERE id=?",(jid,))
 else:
  store.append(owner,args['conversation_id'],args['request_key'],args['message'],None)
  context.initialize(state,owner,args['conversation_id'],args['message'])
 q.save_data(jid,state)
def sync(q,owner,jid):
 r=q.report(owner,jid);s=q.data(jid);chat=s.get('chat')
 if s.get('context'):r['context_status']=s['context']['status'];r['summary_calls']=s['context'].get('summary_calls',0)
 if chat and r['state'] not in ('queued','running'):
  status='done' if r['state']=='done' else 'uncertain'
  answer=json.dumps({'analysis':r['answer'],'finish_reason':'stop'},ensure_ascii=False) if status=='done' else None
  with agent.connect(DATABASE) as db:
   db.execute("UPDATE tasks SET state=?,answer=?,message=CASE WHEN ?='done' THEN message ELSE NULL END WHERE owner=? AND request_key=? AND state='running'",(status,answer,status,owner,chat['request_key']))
   row=db.execute('SELECT message FROM tasks WHERE owner=? AND request_key=?',(owner,chat['request_key'])).fetchone()
  if status=='done' and row and row['message'] is not None:store.append(owner,chat['conversation'],chat['request_key'],row['message'],r['answer'])
 return r
