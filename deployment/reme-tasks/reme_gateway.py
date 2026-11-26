"""Purpose-signed task control on the existing private Yuexi transport."""
import hashlib,hmac,json,re,time,math
from pathlib import Path
import agent
from pilot_v2_handler import handle as previous_handle
from reme_runtime import ROOT,FLAG,Tasks,owner_root
from reme_schema import SYSTEM
from reme_execution import launch
from queue_guard import Denied

PROTOCOL='yuexi-reme-task-v1'
PHASES={'submit':{'request_key','question','scope'},'status':{'task_id'},
 'prepare':{'task_id','request_key','nonce'},'commit':{'task_id','request_key','preparation_id','digest','permit'},
 'cancel':{'task_id','request_key'},'invalidate':set()}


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
 return e


def process(e,core_token,path=None):
 q=Tasks(path);owner=e['owner'];phase=e['phase']
 try:
  q.synchronize(owner,e['grant'])
  if phase=='invalidate':return dict(state='cancelled',epoch=e['grant']['epoch'])
  q.auth(owner,'read')
  if phase=='submit':
   if q.one('SELECT count(*) n FROM jobs')['n']>=512 and not q.one('SELECT id FROM jobs WHERE owner=? AND request=?',owner,e['request_key']):raise Denied('capacity')
   jid=q.submit(owner,e['request_key'],e['question'],e['scope'])
   with q.tx():
    if not q.one('SELECT job FROM task_data WHERE job=?',jid):
     owner_root(owner)
     q.save_data(jid,dict(kind='model',messages=[{'role':'system','content':SYSTEM},{'role':'user','content':e['question']}],seen=[],fetched={},calls=[]))
   return q.report(owner,jid)
  r=q.job(owner,e['task_id'])
  if phase=='status':return q.report(owner,r['id'])
  if r['epoch']!=e['grant']['epoch']:raise Denied('task grant changed')
  if phase=='cancel':
   with q.tx():q.db.execute("UPDATE jobs SET state='cancelled',attempt=NULL WHERE owner=? AND id=? AND state IN ('queued','running')",(owner,r['id']))
   return q.report(owner,r['id'])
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
  if e['phase']!='invalidate' and (not FLAG.exists() or FLAG.read_text().strip()!='synthetic'):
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
 _startup=Tasks();_startup.recover();_startup.db.close()
