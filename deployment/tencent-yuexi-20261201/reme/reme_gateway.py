"""Purpose-signed task control on the existing private Yuexi transport."""
import hashlib,hmac,json,re,time,math,os
from pathlib import Path
import agent
from pilot_v2_handler import handle as previous_handle
from reme_runtime import ROOT,FLAG,Tasks,owner_root
from reme_schema import SYSTEM
from reme_execution import launch
from queue_guard import Denied

PROTOCOL='yuexi-reme-task-v1'
PHASES={'submit':{'request_key','question','scope'},'status':{'task_id'},'chat_reconcile':{'request_key','payload_digest'},
 'delegate_owner':{'owner_expires'},
 'delegate_auto':{'request_key','question','scope','task_expires'},
 'prepare':{'task_id','request_key','nonce'},'commit':{'task_id','request_key','preparation_id','digest','permit'},
 'cancel':{'task_id','request_key'},'invalidate':set(),'auto_memory_settings':{'settings'},'idle_cognition_settings':{'settings'},'cognition_admin':{'admin_request'},'memory_layer_read':{'layer_request'},'model_role_settings':{'role_request'},'context_settings':{'settings'}}


def verify(raw,signature,secret,clock=time.time):
 if len(raw)>8192:raise Denied('size')
 e=json.loads(raw);phase=e.get('phase')
 if phase not in PHASES or set(e)!= {'protocol','phase','owner','timestamp','grant'}|PHASES[phase]:raise Denied('schema')
 key=secret.encode() if isinstance(secret,str) else secret
 expected=hmac.new(key,('mio-yuexi-reme-'+phase+'-v1\n').encode()+raw,hashlib.sha256).hexdigest()
 if not isinstance(signature,str) or not hmac.compare_digest(signature,expected):raise Denied('signature')
 now=clock();g=e['grant']
 if e['protocol']!=PROTOCOL or not isinstance(e['owner'],str) or not re.fullmatch('[a-f0-9]{64}',e['owner']):raise Denied('owner')
 if type(e['timestamp']) not in (int,float) or not math.isfinite(e['timestamp']) or abs(now-e['timestamp'])>5:raise Denied('timestamp')
 if not isinstance(g,dict) or set(g)!= {'epoch','active','expires'} or type(g['epoch']) is not int or g['epoch']<1 or type(g['active']) is not bool:raise Denied('grant')
 if type(g['expires']) not in (int,float) or not math.isfinite(g['expires']):raise Denied('expiry')
 if g['active']:
  if not now<g['expires']<=e['timestamp']+5:raise Denied('expired')
 elif phase!='invalidate' or g['expires']!=0:raise Denied('inactive')
 for field in ('task_id','preparation_id','nonce'):
  if field in e and (not isinstance(e[field],str) or not re.fullmatch('[a-f0-9]{32}',e[field])):raise Denied('identifier')
 if 'request_key' in e and (not isinstance(e['request_key'],str) or not re.fullmatch('[A-Za-z0-9_-]{8,80}',e['request_key'])):raise Denied('request')
 if phase=='delegate_owner':
  end=e['owner_expires']
  if end is not None and (type(end) not in (int,float) or not math.isfinite(end) or end<=now):
   raise Denied('invalid authorization expiry')
 if phase=='delegate_auto':
  end=e['task_expires']
  if type(end) not in (int,float) or not math.isfinite(end) or not now<end<=e['timestamp']+300:
   raise Denied('invalid task window')
 return e


def process(e,core_token,path=None):
 q=Tasks(path);owner=e['owner'];phase=e['phase']
 if FLAG.read_text().strip() in ('formal-readonly','formal-write'):
  c=json.loads((FLAG.parent/'resident-owner.json').read_text())
  if owner!=c['owner']:q.db.close();raise Denied('owner unavailable')
  if FLAG.read_text().strip()=='formal-readonly' and phase in ('submit','delegate_auto') and e['scope']!='read':q.db.close();raise Denied('read only')
 try:
  if phase=='chat_reconcile':
   from chat_reconcile import lookup
   with q.tx():
    return lookup(q,owner,e['grant']['epoch'],e['request_key'],e['payload_digest'])
  q.synchronize(owner,e['grant'])
  if phase=='invalidate':return dict(state='cancelled',epoch=e['grant']['epoch'])
  q.auth(owner,'read')
  # An already persisted owner delegation is sufficient for recovery after an upgrade.
  # A short transport grant alone cannot renew saved settings.
  if phase!='delegate_owner' and os.environ.get('MIO_YUEXI_DELEGATED_TASKS')=='1' and FLAG.read_text().strip()=='formal-write':
   with q.tx():
    current=q.auth(owner,'write',e['grant']['epoch'])
    delegation=q.one('SELECT epoch,expires FROM delegated_owners WHERE owner=?',owner)
    if delegation and delegation['epoch']==current['epoch'] and delegation['expires']>time.time():
     from auto_memory import carry_settings_to_grant
     carry_settings_to_grant(owner,current['epoch'])
  if phase=='model_role_settings':
   from model_role_settings import handle
   try:
    owner_root(owner)
    return handle(q,owner,e)
   except (PermissionError,ValueError,TypeError,OSError) as error:
    raise Denied('model role settings refused') from error
  if phase=='memory_layer_read':
   from memory_layers import layer_response
   with q.tx():
    q.auth(owner,'read',e['grant']['epoch'])
    if time.time()>=e['grant']['expires']:raise Denied('expired layer read')
    result=layer_response(owner,owner_root(owner),e['layer_request'],grant_epoch=e['grant']['epoch'])
    if time.time()>=e['grant']['expires']:raise Denied('expired layer read')
    return result
  if phase=='cognition_admin':
   from cognition_admin import dispatch
   from reme_execution import tool_call
   epoch=e['grant']['epoch']
   with q.tx():
    if not isinstance(e['admin_request'],dict):raise Denied('invalid admin request')
    action=e['admin_request'].get('action')
    request=e['admin_request']
    layer=request.get('layer')
    if action=='browse' and layer in ('L3.1','L4','usage'):
     q.auth(owner,'read',epoch)
     if time.time()>=e['grant']['expires']:raise Denied('expired administrator request')
     from workbench_read import history,usage
     result=usage(q,owner,request) if layer=='usage' else history(owner,epoch,request)
     if time.time()>=e['grant']['expires']:raise Denied('expired administrator request')
     return result
    q.auth(owner,'read' if action in ('read','history','diff','list') else 'write',epoch)
    if time.time()>=e['grant']['expires']:raise Denied('expired administrator request')
    if e['admin_request'].get('layer')=='L3.2':
     if FLAG.read_text().strip()=='formal-readonly' and action not in ('read','history','list'):raise Denied('read only')
     from l32_admin import dispatch as l32_dispatch
     return l32_dispatch(q,owner,epoch,owner_root(owner),e['admin_request'],e['grant']['expires'],tool_call)
    return dispatch(owner,epoch,owner_root(owner),e['admin_request'],e['grant']['expires'],tool_call)
  if phase=='idle_cognition_settings':
   from cognition_idle_budget import settings as idle_settings
   epoch=e['grant']['epoch']
   with q.tx():
    q.auth(owner,'read',epoch)
    if time.time()>=e['grant']['expires']:raise Denied('expired idle settings request')
    current=idle_settings(owner,epoch,e['settings'])
   return dict(state='done',settings=current)
  if phase=='auto_memory_settings':
   from auto_memory import authorization
   owner_root(owner)
   settings=e['settings']
   if settings is not None and (not isinstance(settings,dict) or set(settings)!= {'enabled','expected_revision'} or type(settings['enabled']) is not bool):
    raise Denied('automatic memory settings schema')
   with q.tx():
    q.auth(owner,'read',e['grant']['epoch'])
    if time.time()>=e['grant']['expires']:raise Denied('expired settings request')
    try:
     current=authorization(owner,e['grant']['epoch'],**(settings or {}))
    except PermissionError as error:
     raise Denied('automatic memory settings changed') from error
   return dict(state='done',settings=current)
  if phase=='context_settings':
   from context_model import public_settings,save_settings
   return dict(state='done',settings=public_settings() if e['settings'] is None else save_settings(e['settings']))
  if phase=='delegate_owner':
   if os.environ.get('MIO_YUEXI_DELEGATED_TASKS')!='1' or FLAG.read_text().strip()!='formal-write':
    raise Denied('delegation unavailable')
   with q.tx():
    epoch=e['grant']['epoch']
    q.auth(owner,'write',epoch)
    from auto_memory import carry_settings_to_grant
    carry_settings_to_grant(owner,epoch)
    end=math.inf if e['owner_expires'] is None else e['owner_expires']
    # Same-epoch retries keep the original admission boundary.
    q.db.execute("""INSERT INTO delegated_owners VALUES (?,?,?,(SELECT coalesce(max(rowid),0) FROM jobs))
                    ON CONFLICT(owner) DO UPDATE SET expires=excluded.expires""",(owner,epoch,end))
    q.db.execute("UPDATE grants SET expires=? WHERE owner=? AND epoch=?",(end,owner,epoch))
   return dict(state='done',epoch=epoch)
  if phase=='delegate_auto':
   if os.environ.get('MIO_YUEXI_DELEGATED_TASKS')!='1':raise Denied('delegation disabled')
   from auto_memory_job import JOB_PREFIX, submit
   if e['scope']!='write' or not e['question'].startswith(JOB_PREFIX):
    raise Denied('automatic task required')
   source=e['question'].removeprefix(JOB_PREFIX)
   if e['request_key']!='auto-memory-v2-'+source:
    raise Denied('invalid delegation binding')
   owner_root(owner)
   with q.tx():
    if q.one("SELECT 1 FROM task_data WHERE json_extract(state_json,'$.source_job')=? "
             "AND job NOT IN (SELECT id FROM jobs WHERE owner=? AND request=?)",
             source,owner,e['request_key']):
     raise Denied('source already dispatched')
   report=submit(q,owner,e)
   if report.get('state')=='queued':
    with q.tx():
     q.auth(owner,'write',e['grant']['epoch'])
     job=q.job(owner,report['task_id'])
     if job['epoch']!=e['grant']['epoch'] or job['step']!=0 or job['state']!='queued':
      return report
     q.db.execute('INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)',(job['id'],e['task_expires']))
     q.db.execute('UPDATE grants SET expires=max(expires,?) WHERE owner=?',(e['task_expires'],owner))
   return report
  if phase=='submit':
   from schedule_trigger import QUESTION as SCHEDULE_TICK,EVENTS as SCHEDULE_EVENTS,submit as schedule_submit
   if e['question'] in (SCHEDULE_TICK,SCHEDULE_EVENTS):
    return schedule_submit(q,owner,e)
   from cognition_idle_budget import QUESTION as IDLE_QUESTION,wake
   if e['question']==IDLE_QUESTION:
    return wake(q,owner,e)
   from memory_change_job import RESUME
   if e['question'].startswith(RESUME):
    from memory_change_job import submit_resume
    try:
     owner_root(owner)
     return submit_resume(q,owner,e)
    except PermissionError as error:
     raise Denied('formal change resumption refused') from error
   from memory_maintenance_job import QUESTION as MAINTENANCE_QUESTION, PREVIEW_QUESTION
   if e['question'] in (MAINTENANCE_QUESTION,PREVIEW_QUESTION):
    from memory_maintenance_job import submit as submit_maintenance
    try:
     owner_root(owner)
     return submit_maintenance(q,owner,e)
    except PermissionError as error:
     raise Denied('maintenance task refused') from error
   from auto_memory_job import JOB_PREFIX, submit
   if e['question'].startswith(JOB_PREFIX):
    try:
     return submit(q,owner,e)
    except PermissionError as error:
     raise Denied('automatic memory refused') from error
   if not e['question'].startswith('[REME_CHAT_V1]\n') and not q.has_capacity() and not q.one('SELECT id FROM jobs WHERE owner=? AND request=?',owner,e['request_key']):raise Denied('capacity')
   jid=q.submit(owner,e['request_key'],e['question'],e['scope'])
   with q.tx():
    if not q.one('SELECT job FROM task_data WHERE job=?',jid):
     owner_root(owner)
     q.save_data(jid,dict(kind='model',messages=[{'role':'system','content':SYSTEM},{'role':'user','content':e['question']}],seen=[],fetched={},calls=[]))
   with q.tx():
    initialize_chat(q,owner,jid,e['question'])
    if (e['question'].startswith('[REME_CHAT_V1]\n') and os.environ.get('MIO_YUEXI_DELEGATED_TASKS')=='1'
        and FLAG.read_text().strip()=='formal-write'):
     job=q.job(owner,jid);data=q.data(jid)
     delegation=q.one('SELECT d.expires FROM delegated_owners d JOIN jobs j ON j.owner=d.owner AND j.epoch=d.epoch WHERE j.id=? AND d.owner=? AND j.rowid>d.start_row',jid,owner)
     if job['state']=='queued' and job['epoch']==e['grant']['epoch'] and delegation:
      end=min(data.get('chat_deadline',0),delegation['expires'])
      if end>q.clock():q.db.execute('INSERT OR IGNORE INTO delegated_tasks VALUES (?,?)',(jid,end))
   return chat_report(q,owner,jid)
  r=q.job(owner,e['task_id'])
  if phase=='status':return chat_report(q,owner,r['id'])
  if FLAG.read_text().strip()=='formal-readonly' and phase in ('prepare','commit') and r['scope']!='read':raise Denied('read only')
  if r['epoch']!=e['grant']['epoch']:raise Denied('task grant changed')
  if phase=='cancel':
   from chat_result_guard import cancel_pending
   with q.tx():cancel_pending(q,owner,r['id'])
   return chat_report(q,owner,r['id'])
  if phase in ('prepare','commit') and q.one('SELECT job FROM delegated_tasks WHERE job=?',r['id']):
   return chat_report(q,owner,r['id'])
  if phase=='prepare':return q.prepare(owner,r['id'],e['request_key'],e['nonce'])
  p=e['permit']
  if not isinstance(p,dict) or set(p)!= {'owner','job','epoch','step','expires','nonce','scope'} or p['owner']!=owner or p['job']!=r['id'] or p['epoch']!=e['grant']['epoch'] or p['expires']>e['grant']['expires']:
   raise Denied('permit binding')
  return launch(q,owner,e,core_token)
 finally:q.db.close()


def handle(raw,signature,secret,database,core_token,now=None,caller=None):
 envelope=json.loads(raw)
 if not isinstance(envelope,dict) or envelope.get('protocol')!=PROTOCOL:
  return previous_handle(raw,signature,secret,database,core_token,now=now,caller=caller)
 owner=envelope.get('owner');phase=envelope.get('phase')
 try:
  e=verify(raw,signature,secret)
  if e['phase']!='invalidate' and (not FLAG.exists() or FLAG.read_text().strip() not in ('synthetic','formal-readonly','formal-write')):
   raise Denied('disabled')
  result=process(e,core_token)
 except (Denied,ValueError,KeyError,TypeError):
  # Invalid signatures never receive a fabricated success or any task data.
  raise agent.Refusal('reme_refused') from None
 return dict(protocol=PROTOCOL,owner=owner,phase=phase,**result)


# This import occurs only in the bridge's exclusive process startup, after all
# workers in its previous process have been stopped by systemd.
if Path(__file__).resolve().parent==FLAG.parent:
 ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
 # Initialize additive context schema before the resident read-only L4 host starts.
 from contextlib import closing
 from context_store import connect as open_context
 with closing(open_context()):pass
 _startup=Tasks();_startup.recover();_startup.db.close()

from resident_host import start as start_resident
if FLAG.exists() and FLAG.read_text().strip() in ("synthetic","formal-readonly","formal-write"):start_resident()

from chat_adapter import initialize as initialize_chat, sync as chat_report
