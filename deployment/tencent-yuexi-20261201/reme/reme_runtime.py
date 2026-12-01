"""Trusted signed-grant adapter around the reviewed persistent Queue prototype."""
from pathlib import Path
import hashlib,json,time,uuid
from queue_guard import Queue,Denied,digest

ROOT=Path('/var/lib/mio-yuexi-reme')
FLAG=Path('/opt/mio-yuexi/reme/enabled')


class Tasks(Queue):
 def __init__(self,path=None,clock=time.time):
  super().__init__(str(path or ROOT/'tasks.sqlite'),clock)
  self.db.executescript('''CREATE TABLE IF NOT EXISTS delegated_owners(owner TEXT PRIMARY KEY,epoch INT NOT NULL,expires REAL NOT NULL,start_row INT NOT NULL);
   CREATE TABLE IF NOT EXISTS delegated_tasks(job TEXT PRIMARY KEY, expires REAL NOT NULL);
   CREATE TABLE IF NOT EXISTS task_data(job TEXT PRIMARY KEY,state_json TEXT NOT NULL);
   CREATE TABLE IF NOT EXISTS preparations(id TEXT PRIMARY KEY,owner TEXT,request TEXT,job TEXT,epoch INT,step INT,digest TEXT,nonce TEXT,expires REAL,used INT DEFAULT 0,UNIQUE(owner,request));
   CREATE TABLE IF NOT EXISTS notebook_due_receipts(
    owner TEXT NOT NULL,item TEXT NOT NULL,due TEXT NOT NULL,
    job TEXT NOT NULL,shown INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(owner,item,due));
   CREATE INDEX IF NOT EXISTS notebook_due_job ON notebook_due_receipts(job);
   CREATE TRIGGER IF NOT EXISTS notebook_due_finish AFTER UPDATE OF state ON jobs
    WHEN NEW.state IN ('done','failed','cancelled','uncertain')
    BEGIN
      UPDATE notebook_due_receipts SET shown=1 WHERE job=NEW.id AND owner=NEW.owner AND shown=0 AND NEW.state='done';
      DELETE FROM notebook_due_receipts WHERE job=NEW.id AND owner=NEW.owner AND shown=0 AND NEW.state<>'done';
    END;
   CREATE TRIGGER IF NOT EXISTS task_clear_maintenance_l4 AFTER UPDATE OF state ON jobs
   WHEN NEW.state IN ('done','failed','cancelled','uncertain')
   BEGIN UPDATE task_data SET state_json=json_remove(state_json,'$.maintenance_l4')
   WHERE job=NEW.id AND json_type(state_json,'$.maintenance_l4') IS NOT NULL; END;''')

 def synchronize(self,owner,g):
  # This mirror is updated only after transport HMAC verification. It is not authority.
  with self.tx():
   old=self.one('SELECT * FROM grants WHERE owner=?',owner)
   epoch=g['epoch']
   if old and epoch<old['epoch']:raise Denied('stale grant')
   if old and epoch==old['epoch'] and not old['active'] and g['active']:raise Denied('revoked epoch')
   if old and epoch>old['epoch'] or not g['active']:
    self.db.execute('DELETE FROM delegated_owners WHERE owner=?',(owner,))
    self.db.execute("UPDATE jobs SET state='cancelled' WHERE owner=? AND state IN ('queued','running')",(owner,))
   expires=g['expires'] if g['active'] else 0
   if old and old['epoch']==epoch and old['active'] and g['active']:
    expires=max(expires,old['expires'])
   self.db.execute('INSERT OR REPLACE INTO grants VALUES(?,?,?,?,?)',(owner,epoch,expires,int(g['active']),'write'))

 def job(self,owner,jid):
  r=self.one('SELECT * FROM jobs WHERE owner=? AND id=?',owner,jid)
  if not r:raise Denied('not found')
  return r

 def data(self,jid):return json.loads(self.one('SELECT state_json FROM task_data WHERE job=?',jid)['state_json'])

 def save_data(self,jid,data):
  # An old worker must not restore archive evidence after cancellation/recovery.
  payload=json.dumps(data,ensure_ascii=False)
  self.db.execute("""INSERT OR REPLACE INTO task_data(job,state_json)
   SELECT ?, CASE WHEN EXISTS (SELECT 1 FROM jobs WHERE id=? AND state IN ('done','failed','cancelled','uncertain'))
   THEN json_remove(?,'$.maintenance_l4') ELSE ? END""",(jid,jid,payload,payload))

 def report(self,owner,jid):
  r=self.job(owner,jid);data=self.data(jid)
  return dict(task_id=jid,state=r['state'],scope=r['scope'],step=r['step'],
   next_action=data.get('kind'),calls=data.get('calls',[]),answer=data.get('answer'),
   l33_handoff=data.get('l33_handoff'),maintenance_tier=data.get('maintenance_tier'),maintenance_forced=data.get('maintenance_forced'),maintenance_force_status=data.get('maintenance_force_status'),maintenance_progress=data.get('maintenance_progress'),error=data.get('error'),model_failure=data.get('model_failure'),model_usage=data.get('model_usage',[]),effects=data.get('effects',[]),model_attempts=data.get('model_attempts',0),waiting_for_permit=r['state']=='queued')

 def prepare(self,owner,jid,request,nonce):
  with self.tx():
   r=self.job(owner,jid);self.auth(owner,r['scope'],r['epoch'])
   if r['state']!='queued':return self.report(owner,jid)
   data=self.data(jid);h=digest([r['digest'],r['step'],data])
   old=self.one('SELECT * FROM preparations WHERE owner=? AND request=?',owner,request)
   if old:
    if old['job']!=jid or old['nonce']!=nonce or old['digest']!=h:raise Denied('prepare conflict')
    p=old
   else:
    if self.one('SELECT count(*) n FROM preparations')['n']>=2048:raise Denied('preparation capacity')
    pid=uuid.uuid4().hex;expires=self.clock()+25
    self.db.execute('INSERT INTO preparations VALUES(?,?,?,?,?,?,?,?,?,0)',(pid,owner,request,jid,r['epoch'],r['step'],h,nonce,expires))
    p=self.one('SELECT * FROM preparations WHERE id=?',pid)
   return dict(state='prepared',task_id=jid,scope=r['scope'],step=r['step'],
    preparation_id=p['id'],digest=p['digest'],expires=p['expires'],next_action=data['kind'])

 def claim_preparation(self,owner,e):
  with self.tx():
   p=self.one('SELECT * FROM preparations WHERE id=? AND owner=?',e['preparation_id'],owner)
   r=self.job(owner,e['task_id']);data=self.data(r['id'])
   if not p or p['job']!=r['id'] or p['request']!=e['request_key'] or p['digest']!=e['digest'] or p['nonce']!=e['permit']['nonce']:
    raise Denied('preparation mismatch')
   if p['used']:
    consumed=self.one('SELECT digest FROM permits WHERE nonce=? AND job=?',e['permit']['nonce'],r['id'])
    if not consumed or consumed['digest']!=digest(e['permit']):raise Denied('changed consumed permit')
    return None
   if p['epoch']!=r['epoch'] or p['step']!=r['step'] or p['digest']!=digest([r['digest'],r['step'],data]) or self.clock()>=p['expires']:raise Denied('stale preparation')
   self.check(r,e['permit'])
   self.db.execute('UPDATE preparations SET used=1 WHERE id=?',(p['id'],))
   return r['step']


def owner_root(owner):
 config=Path('/opt/mio-yuexi/reme/resident-owner.json')
 if config.exists():
  c=json.loads(config.read_text())
  if c.get('mode') in ('formal-readonly','formal-write'):
   if owner!=c['owner']:raise Denied('owner unavailable')
   return Path(c['root'])
 path=ROOT/'owners'/owner
 if not path.exists():
  (path/'workspace'/'digest').mkdir(parents=True,mode=0o700)
  (path/'workspace/digest/lighthouse.md').write_text('# 虚构灯塔\n灯塔编号：青石4821。\n')
  (path/'workspace/digest/bookshelf.md').write_text('# 虚构书柜\n书柜编号：白桦2048。\n')
 return path
