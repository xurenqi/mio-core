"""Owner/session-scoped immutable raw turns and versioned summary provenance."""
import sqlite3,json,time,hashlib
from pathlib import Path
ROOT=Path('/var/lib/mio-yuexi-reme')
def connect():
 d=sqlite3.connect(ROOT/'context.sqlite',timeout=3);d.row_factory=sqlite3.Row
 (ROOT/'context.sqlite').chmod(0o600)
 d.executescript('''PRAGMA journal_mode=WAL;
 CREATE TABLE IF NOT EXISTS sessions(owner TEXT,conversation TEXT,generation INTEGER DEFAULT 0,revision INTEGER DEFAULT 0,PRIMARY KEY(owner,conversation));
 CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY,owner TEXT,conversation TEXT,generation INTEGER,request_key TEXT,user TEXT,assistant TEXT,created REAL,UNIQUE(owner,request_key));
 CREATE TABLE IF NOT EXISTS summaries(id INTEGER PRIMARY KEY,owner TEXT,conversation TEXT,generation INTEGER,revision INTEGER,parent INTEGER,text TEXT,covered_ids TEXT,source_sha TEXT,through_turn INTEGER,created REAL);
 CREATE TABLE IF NOT EXISTS clears(owner TEXT,request_key TEXT,conversation TEXT,generation INTEGER,created REAL,PRIMARY KEY(owner,request_key));''')
 if 'input_ids' not in {r[1] for r in d.execute('PRAGMA table_info(summaries)')}:d.execute('ALTER TABLE summaries ADD COLUMN input_ids TEXT')
 return d
def session(d,owner,conversation):
 d.execute('INSERT OR IGNORE INTO sessions(owner,conversation) VALUES(?,?)',(owner,conversation))
 return dict(d.execute('SELECT * FROM sessions WHERE owner=? AND conversation=?',(owner,conversation)).fetchone())
def append(owner,conversation,key,user,assistant,created=None):
 with connect() as d:
  d.execute('BEGIN IMMEDIATE');s=session(d,owner,conversation)
  r=d.execute('INSERT OR IGNORE INTO turns(owner,conversation,generation,request_key,user,assistant,created) VALUES(?,?,?,?,?,?,?)',(owner,conversation,s['generation'],key,user,assistant,created or time.time()))
  if not r.rowcount and assistant is not None:
   r=d.execute('UPDATE turns SET assistant=? WHERE owner=? AND request_key=? AND assistant IS NULL',(assistant,owner,key))
  if r.rowcount:d.execute('UPDATE sessions SET revision=revision+1 WHERE owner=? AND conversation=?',(owner,conversation))
def clear(owner,conversation,key):
 with connect() as d:
  d.execute('BEGIN IMMEDIATE');s=session(d,owner,conversation)
  r=d.execute('INSERT OR IGNORE INTO clears VALUES(?,?,?,?,?)',(owner,key,conversation,s['generation'],time.time()))
  if r.rowcount:d.execute('UPDATE sessions SET generation=generation+1,revision=revision+1 WHERE owner=? AND conversation=?',(owner,conversation))
def load(owner,conversation):
 with connect() as d:
  s=session(d,owner,conversation)
  a=d.execute('SELECT * FROM summaries WHERE owner=? AND conversation=? AND generation=? ORDER BY id DESC LIMIT 1',(owner,conversation,s['generation'])).fetchone();a=dict(a) if a else None
  turns=list(d.execute('SELECT * FROM turns WHERE owner=? AND conversation=? AND generation=? AND id>? ORDER BY id',(owner,conversation,s['generation'],a['through_turn'] if a else 0)))
 rows=[]
 for r in turns:
  if r['assistant'] is None:continue
  rows.extend([{'id':str(r['id'])+':user','role':'user','content':r['user']},{'id':str(r['id'])+':assistant','role':'assistant','content':r['assistant']}])
 return s,a,rows
def commit(owner,conversation,s,parent,result,rows):
 source=[r for r in rows if r['id'] in result.covered_ids]
 if [r['id'] for r in source]!=list(result.covered_ids):raise ValueError('summary source mismatch')
 digest=hashlib.sha256(json.dumps({'messages':rows,'previous_summary':parent['source_sha'] if parent else None},ensure_ascii=False,sort_keys=True).encode()).hexdigest()
 through=int(result.covered_ids[-1].split(':')[0])
 with connect() as d:
  d.execute('BEGIN IMMEDIATE');current=session(d,owner,conversation)
  if current['generation']!=s['generation'] or current['revision']!=s['revision']:raise PermissionError('session changed during summary')
  d.execute('INSERT INTO summaries(owner,conversation,generation,revision,parent,text,covered_ids,source_sha,through_turn,created,input_ids) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(owner,conversation,s['generation'],s['revision'],parent['id'] if parent else None,result.summary,json.dumps(result.covered_ids),digest,through,time.time(),json.dumps([r['id'] for r in rows])))
 return digest
