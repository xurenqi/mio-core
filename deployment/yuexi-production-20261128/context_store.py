"""Owner/session-scoped immutable raw turns and versioned summary provenance."""
import sqlite3,json,hashlib
from system_clock import now
from pathlib import Path
ROOT=Path('/var/lib/mio-yuexi-reme')
def connect():
 d=sqlite3.connect(ROOT/'context.sqlite',timeout=3);d.row_factory=sqlite3.Row
 (ROOT/'context.sqlite').chmod(0o600)
 d.executescript('''PRAGMA journal_mode=WAL;
 CREATE TABLE IF NOT EXISTS sessions(owner TEXT,conversation TEXT,generation INTEGER DEFAULT 0,revision INTEGER DEFAULT 0,PRIMARY KEY(owner,conversation));
 CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY,owner TEXT,conversation TEXT,generation INTEGER,request_key TEXT,user TEXT,assistant TEXT,created REAL,UNIQUE(owner,request_key));
 CREATE TABLE IF NOT EXISTS summaries(id INTEGER PRIMARY KEY,owner TEXT,conversation TEXT,generation INTEGER,revision INTEGER,parent INTEGER,text TEXT,covered_ids TEXT,source_sha TEXT,through_turn INTEGER,created REAL);
 CREATE TABLE IF NOT EXISTS clears(owner TEXT,request_key TEXT,conversation TEXT,generation INTEGER,created REAL,PRIMARY KEY(owner,request_key));
 CREATE TABLE IF NOT EXISTS layer_review_history(owner TEXT NOT NULL,job_id TEXT NOT NULL,grant_epoch INTEGER NOT NULL,proposal_sha TEXT NOT NULL,decision TEXT NOT NULL,reason TEXT);
 CREATE TABLE IF NOT EXISTS layer_change_candidates(owner TEXT NOT NULL,job_id TEXT NOT NULL,grant_epoch INTEGER NOT NULL,proposal_sha TEXT NOT NULL,proposal TEXT NOT NULL,status TEXT NOT NULL,PRIMARY KEY(owner,job_id));
 CREATE TABLE IF NOT EXISTS maintenance_checks(owner TEXT NOT NULL,turn_id INTEGER NOT NULL,completed_turns INTEGER NOT NULL,grant_epoch INTEGER NOT NULL,tier INTEGER,status TEXT NOT NULL,PRIMARY KEY(owner,turn_id));''')
 if 'input_ids' not in {r[1] for r in d.execute('PRAGMA table_info(summaries)')}:d.execute('ALTER TABLE summaries ADD COLUMN input_ids TEXT')
 return d
def session(d,owner,conversation):
 d.execute('INSERT OR IGNORE INTO sessions(owner,conversation) VALUES(?,?)',(owner,conversation))
 return dict(d.execute('SELECT * FROM sessions WHERE owner=? AND conversation=?',(owner,conversation)).fetchone())
def append(owner,conversation,key,user,assistant,created=None):
 with connect() as d:
  d.execute('BEGIN IMMEDIATE');s=session(d,owner,conversation)
  r=d.execute('INSERT OR IGNORE INTO turns(owner,conversation,generation,request_key,user,assistant,created) VALUES(?,?,?,?,?,?,?)',(owner,conversation,s['generation'],key,user,assistant,now() if created is None else created))
  if not r.rowcount and assistant is not None:
   r=d.execute('UPDATE turns SET assistant=? WHERE owner=? AND request_key=? AND assistant IS NULL',(assistant,owner,key))
  if r.rowcount:d.execute('UPDATE sessions SET revision=revision+1 WHERE owner=? AND conversation=?',(owner,conversation))
def clear(owner,conversation,key):
 with connect() as d:
  d.execute('BEGIN IMMEDIATE');s=session(d,owner,conversation)
  r=d.execute('INSERT OR IGNORE INTO clears VALUES(?,?,?,?,?)',(owner,key,conversation,s['generation'],now()))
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
  d.execute('INSERT INTO summaries(owner,conversation,generation,revision,parent,text,covered_ids,source_sha,through_turn,created,input_ids) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(owner,conversation,s['generation'],s['revision'],parent['id'] if parent else None,result.summary,json.dumps(result.covered_ids),digest,through,now(),json.dumps([r['id'] for r in rows])))
 return digest


def archive_turns(owner, conversation, *, before, count_text, max_tokens=8000, generation=None):
    """Read an owner-scoped page of whole, completed L4 turns."""
    from contextlib import closing
    from memory_layer_policy import L4_READ_TOKEN_LIMIT

    if not 1 <= max_tokens <= L4_READ_TOKEN_LIMIT:
        raise ValueError("invalid archive token budget")
    if before is not None and (type(before) is not int or before < 1):
        raise ValueError("invalid archive cursor")
    records = []
    remaining = max_tokens
    next_before = None
    with closing(connect()) as db:
        rows = db.execute(
            """SELECT id,generation,user,assistant FROM turns
            WHERE owner=? AND conversation=? AND assistant IS NOT NULL
              AND (? IS NULL OR generation=?)
              AND (? IS NULL OR id<?) ORDER BY id DESC""",
            (owner, conversation, generation, generation, before, before),
        )
        for row in rows:
            cost = count_text(row["user"]) + count_text(row["assistant"]) + 12
            if cost > remaining:
                # A single oversized turn is never cut or allowed to leak past the bound.
                next_before = records[-1]["id"] if records else row["id"]
                return {"turns": records, "next_before": next_before,
                        "tokens": max_tokens - remaining, "oversized": not records}
            records.append(dict(row))
            remaining -= cost
    return {"turns": records, "next_before": next_before,
            "tokens": max_tokens - remaining, "oversized": False}


def recent_turns(owner, conversation, limit=5):
    """Read whole completed turns from the current generation, regardless of old summaries."""
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("invalid recent turn limit")
    from contextlib import closing
    with closing(connect()) as db, db:
        db.execute("BEGIN")
        state = db.execute(
            "SELECT * FROM sessions WHERE owner=? AND conversation=?", (owner, conversation)
        ).fetchone()
        if state is None:
            return {"generation": 0, "revision": 0}, []
        rows = list(db.execute(
            """SELECT id,user,assistant FROM turns
            WHERE owner=? AND conversation=? AND generation=? AND assistant IS NOT NULL
            ORDER BY id DESC LIMIT ?""", (owner, conversation, state["generation"], limit),
        ))
        return dict(state), [
            {"id": row["id"], "user": row["user"], "assistant": row["assistant"]}
            for row in reversed(rows)
        ]
