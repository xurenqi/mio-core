"""Local queue prototype. Grant and permit input MUST come from a trusted adapter."""
import sqlite3,json,hashlib,uuid,time,re
from contextlib import contextmanager
class Denied(Exception): pass
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
class Queue:
 def __init__(self,path,clock=time.time):
  self.clock=clock;self.db=sqlite3.connect(path,isolation_level=None,timeout=3);self.db.row_factory=sqlite3.Row
  self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
  self.db.executescript("""CREATE TABLE IF NOT EXISTS grants(owner TEXT PRIMARY KEY,epoch INT,expires REAL,active INT,scope TEXT);CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,owner TEXT,request TEXT,digest TEXT,question TEXT,epoch INT,scope TEXT,state TEXT,step INT DEFAULT 0,attempt TEXT,receipt TEXT,UNIQUE(owner,request));CREATE TABLE IF NOT EXISTS permits(nonce TEXT PRIMARY KEY,job TEXT,step INT,digest TEXT);""")
 @contextmanager
 def tx(self):
  self.db.execute('BEGIN IMMEDIATE')
  try:yield;self.db.execute('COMMIT')
  except BaseException:self.db.execute('ROLLBACK');raise
 def one(self,sql,*args):return self.db.execute(sql,args).fetchone()
 def grant(self,owner,epoch,expires,scope):
  with self.tx():
   p=self.one('SELECT epoch FROM grants WHERE owner=?',owner)
   if (p and epoch<=p['epoch']) or expires<=self.clock() or scope not in ('read','write'):raise Denied('bad grant')
   self.db.execute('INSERT OR REPLACE INTO grants VALUES(?,?,?,?,?)',(owner,epoch,expires,1,scope))
   self.db.execute("UPDATE jobs SET state='cancelled' WHERE owner=? AND state='queued' AND epoch!=?",(owner,epoch))
 def revoke(self,owner):
  with self.tx():
   self.db.execute('UPDATE grants SET active=0,epoch=epoch+1 WHERE owner=?',(owner,))
   self.db.execute("UPDATE jobs SET state='cancelled' WHERE owner=? AND state='queued'",(owner,))
 def auth(self,owner,scope,epoch=None):
  g=self.one('SELECT * FROM grants WHERE owner=?',owner)
  if not g or not g['active'] or self.clock()>=g['expires'] or (epoch is not None and epoch!=g['epoch']) or (scope=='write' and g['scope']!='write'):raise Denied('authorization_required')
  return g
 def has_capacity(self):
  # Only queued/running jobs can dispatch. Uncertain jobs are quarantined
  # under existing reconciliation rules; history is retained for receipts.
  return self.one("SELECT count(*) n FROM jobs WHERE state IN ('queued','running')")['n'] < 512
 def submit(self,owner,request,question,scope):
  if not re.fullmatch('[a-zA-Z0-9_-]{8,80}',request) or not isinstance(question,str) or not 0<len(question.encode())<=4000 or scope not in ('read','write'):raise Denied('bad request')
  h=digest([question,scope])
  with self.tx():
   g=self.auth(owner,scope);p=self.one('SELECT * FROM jobs WHERE owner=? AND request=?',owner,request)
   if p:
    if p['digest']!=h:raise Denied('request conflict')
    return p['id']
   if not question.startswith('[REME_CHAT_V1]\n') and not self.has_capacity():raise Denied('capacity')
   jid=uuid.uuid4().hex
   self.db.execute("INSERT INTO jobs(id,owner,request,digest,question,epoch,scope,state) VALUES(?,?,?,?,?,?,?,'queued')",(jid,owner,request,h,question,g['epoch'],scope));return jid
 def status(self,owner,jid):
  self.auth(owner,'read');r=self.one('SELECT id,state,step,receipt FROM jobs WHERE id=? AND owner=?',jid,owner)
  if not r:raise Denied('not found')
  return dict(r)
 def check(self,r,p):
  g=self.auth(r['owner'],r['scope'],r['epoch']);now=self.clock()
  if set(p)!={'owner','job','epoch','step','expires','nonce','scope'} or any(p[k]!=r[v] for k,v in [('owner','owner'),('job','id'),('epoch','epoch'),('step','step'),('scope','scope')]) or not now<p['expires']<=min(now+5,g['expires']) or not re.fullmatch('[a-f0-9]{32}',p['nonce']):raise Denied('invalid or expired permit')
 def begin(self,owner,jid,step,p):
  with self.tx():
   r=self.one('SELECT * FROM jobs WHERE id=? AND owner=?',jid,owner)
   if not r or r['state']!='queued' or r['step']!=step:raise Denied('not runnable')
   self.check(r,p)
   try:self.db.execute('INSERT INTO permits VALUES(?,?,?,?)',(p['nonce'],jid,step,digest(p)))
   except sqlite3.IntegrityError:raise Denied('replay')
   a=uuid.uuid4().hex;self.db.execute("UPDATE jobs SET state='running',attempt=? WHERE id=?",(a,jid));return a
 def commit(self,owner,jid,attempt,p,effect,final=False):
  # Local revocation serialized with effect. Unconfirmed external effects are never replayed.
  with self.tx():
   r=self.one('SELECT * FROM jobs WHERE id=? AND owner=?',jid,owner)
   if not r or r['state']!='running' or r['attempt']!=attempt:raise Denied('not running')
   self.check(r,p);used=self.one('SELECT * FROM permits WHERE nonce=? AND job=? AND step=?',p['nonce'],jid,r['step'])
   if not used or used['digest']!=digest(p):raise Denied('permit changed')
   result=effect();self.db.execute('UPDATE jobs SET state=?,step=step+1,receipt=?,attempt=NULL WHERE id=?',('done' if final else 'queued',json.dumps(result,ensure_ascii=False),jid));return result
 def recover(self):
  # Exclusive startup only, after previous worker is stopped.
  with self.tx():return self.db.execute("UPDATE jobs SET state='uncertain' WHERE state='running'").rowcount
