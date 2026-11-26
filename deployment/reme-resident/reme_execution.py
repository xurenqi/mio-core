"""One separately permitted action per worker; status never schedules work."""
from pathlib import Path
import json,os,subprocess,threading,time
import agent
from queue_guard import Denied
from reme_runtime import Tasks,owner_root
from reme_schema import READ,SYSTEM,bounded,model_result

LIMIT=threading.BoundedSemaphore(2)
MODEL_LIMIT=threading.BoundedSemaphore(1)
PYTHON='/home/ubuntu/reme-pilot.UMyR14/venv/bin/python'
PREFIX='[REME_TASK_PLAN_V1]\n'


def tool_call(root,pending,expires):
 from resident_lifecycle import active_bridge
 resident=active_bridge()
 if resident is not None:return resident(root,pending,expires)
 env={'PATH':'/usr/bin:/bin','HOME':str(root),'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','REME_PERMIT_UNTIL':str(expires),'REME_TASK_SCOPE':'read' if pending['name'] in READ else 'write'}
 p=subprocess.run([PYTHON,str(Path(__file__).with_name('reme_tool_client.py'))],
  input=json.dumps({'name':pending['name'],'args':pending['args']},ensure_ascii=False),
  text=True,capture_output=True,cwd=root,env=env,timeout=max(.05,min(5,expires-time.time())),check=True)
 return json.loads(p.stdout)


def complete_model(q,owner,jid,attempt,result):
 with q.tx():
  r=q.job(owner,jid)
  if r['state']!='running' or r['attempt']!=attempt:return
  g=q.one('SELECT * FROM grants WHERE owner=?',owner)
  if not g or not g['active'] or g['epoch']!=r['epoch']:
   q.db.execute("UPDATE jobs SET state='cancelled',attempt=NULL WHERE id=?",(jid,));return
  state=q.data(jid);updated=model_result(result,state,r['scope'])
  state=updated['state'];final=updated.get('final')
  if final is not None:state.update(kind='complete',answer=final)
  q.save_data(jid,state)
  q.db.execute('UPDATE jobs SET state=?,step=step+1,attempt=NULL,receipt=? WHERE id=?',
   ('done' if final is not None else 'queued',json.dumps({'model_completed':True}),jid))


def execute(owner,jid,attempt,permit,core_token,path=None,model_caller=None,tools=None,model_reserved=False):
 q=Tasks(path)
 try:
  r=q.job(owner,jid);state=q.data(jid)
  if r['state']!='running' or r['attempt']!=attempt:return
  if time.time()>=permit['expires']:raise Denied('lease expired before action')
  if state['kind']=='model':
   with q.tx():
    current=q.job(owner,jid)
    if current['state']!='running' or current['attempt']!=attempt:return
    q.auth(owner,current['scope'],current['epoch'])
    state['model_attempts']=state.get('model_attempts',0)+1;q.save_data(jid,state)
   payload=json.dumps(bounded({'messages':state['messages'],'scope':r['scope']}),ensure_ascii=False,separators=(',',':'))
   if model_caller:result=model_caller(payload)
   else:
    result=agent.core_call('tools/call',{'name':'yuexi_analyze','arguments':{'prompt':PREFIX+payload}},core_token)
    result=json.loads('\n'.join(p['text'] for p in result.get('content',[]) if p.get('type')=='text'))
   needle=core_token.decode() if isinstance(core_token,bytes) else core_token
   if needle and needle in json.dumps(result,ensure_ascii=False):raise ValueError('credential echo')
   complete_model(q,owner,jid,attempt,result)
  else:
   pending=state['pending'];name=pending['name']
   if r['scope']=='read' and name not in READ:raise PermissionError('read-only task')
   def effect():
    # Queue serializes local revoke against the short tool transaction.
    if time.time()>=permit['expires']:raise Denied('expired before tool')
    out=(tools or tool_call)(owner_root(owner),pending,permit['expires'])
    if time.time()>=permit['expires']:raise TimeoutError('tool confirmation after deadline')
    if out['isError'] and name not in READ:raise RuntimeError('write outcome not confirmed')
    if name=='memory_fetch' and not out['isError']:
     record=json.loads(out['answer']);state['fetched'][record['path']]=record['revision']
    if name not in READ and not out['isError']:
     record=json.loads(out['answer']);state['fetched'][record['path']]=record['revision']
     state.setdefault('effects',[]).append({k:record[k] for k in ('path','revision','previous_version') if k in record})
    state['messages'].append({'role':'tool','tool_call_id':pending['id'],'content':json.dumps(out,ensure_ascii=False)})
    state['calls'].append(name);state['kind']='model';state.pop('pending');bounded(state)
    q.save_data(jid,state);return {'tool':name,'isError':out['isError']}
   q.commit(owner,jid,attempt,permit,effect)
 except Exception as error:
  with q.tx():
   r=q.job(owner,jid)
   if r['state']=='running' and r['attempt']==attempt:
    data=q.data(jid);data['error']=type(error).__name__;q.save_data(jid,data)
    # Unknown external outcome is durable and never automatically replayed.
    q.db.execute("UPDATE jobs SET state='uncertain',attempt=NULL WHERE id=?",(jid,))
 finally:
  q.db.close()
  if model_reserved:MODEL_LIMIT.release()
  LIMIT.release()


def launch(q,owner,e,core_token):
 if not LIMIT.acquire(blocking=False):return dict(state='busy',task_id=e['task_id'])
 reserved=False
 try:
  if q.data(e['task_id'])['kind']=='model':
   reserved=MODEL_LIMIT.acquire(blocking=False)
   if not reserved:LIMIT.release();return dict(state='busy',task_id=e['task_id'])
  step=q.claim_preparation(owner,e)
  if step is None:
   if reserved:MODEL_LIMIT.release()
   LIMIT.release();return q.report(owner,e['task_id'])
  if step>=24:raise Denied('task action bound')
  attempt=q.begin(owner,e['task_id'],step,e['permit'])
  threading.Thread(target=execute,args=(owner,e['task_id'],attempt,e['permit'],core_token),kwargs={'model_reserved':reserved},daemon=True).start()
  return dict(state='running',task_id=e['task_id'],step=step,scope=e['permit']['scope'])
 except Exception:
  if reserved:MODEL_LIMIT.release()
  LIMIT.release();raise
