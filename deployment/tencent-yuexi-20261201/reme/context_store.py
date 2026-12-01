"""Owner/session-scoped immutable raw turns and versioned summary provenance."""
import sqlite3,json,hashlib
from system_clock import now
from pathlib import Path
ROOT=Path('/var/lib/mio-yuexi-reme')
def readonly():
 d=sqlite3.connect((ROOT/'context.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=1)
 d.row_factory=sqlite3.Row
 d.execute('PRAGMA query_only=ON')
 return d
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
 d.executescript("""CREATE TABLE IF NOT EXISTS l33_current (
 owner TEXT PRIMARY KEY, content TEXT NOT NULL, created REAL, updated REAL NOT NULL, revision INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS l33_archive (
 id INTEGER PRIMARY KEY, owner TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL,
 updated REAL NOT NULL, archived REAL NOT NULL, revision INTEGER NOT NULL, UNIQUE(owner,revision));
 CREATE TABLE IF NOT EXISTS l33_operations (
 owner TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, receipt TEXT NOT NULL,
 PRIMARY KEY(owner,operation_id));
 CREATE TRIGGER IF NOT EXISTS l33_archive_id_guard BEFORE INSERT ON l33_archive
 WHEN EXISTS(SELECT 1 FROM turns WHERE id=NEW.id)
 BEGIN SELECT RAISE(ABORT,'archive id collision'); END;
 CREATE TRIGGER IF NOT EXISTS l33_turn_id_guard AFTER INSERT ON turns
 WHEN EXISTS(SELECT 1 FROM l33_archive WHERE id=NEW.id)
 BEGIN SELECT RAISE(ABORT,'archive id collision'); END;
 CREATE VIEW IF NOT EXISTS l4_records AS
 SELECT id,owner,conversation,generation,user,assistant,created,'dialogue' AS source_kind,
 NULL AS note_created,NULL AS note_revision,NULL AS archived_at FROM turns
 UNION ALL SELECT id,owner,'L3.3',NULL,'',content,updated,'l33_note',created,revision,archived FROM l33_archive;
 """)
 if 'input_ids' not in {r[1] for r in d.execute('PRAGMA table_info(summaries)')}:d.execute('ALTER TABLE summaries ADD COLUMN input_ids TEXT')
 return d
def session(d,owner,conversation):
 d.execute('INSERT OR IGNORE INTO sessions(owner,conversation) VALUES(?,?)',(owner,conversation))
 return dict(d.execute('SELECT * FROM sessions WHERE owner=? AND conversation=?',(owner,conversation)).fetchone())
def _archived_request(db,owner,key):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l4_archived_requests'").fetchone():return False
    return db.execute("SELECT 1 FROM l4_archived_requests WHERE owner=? AND request_key=?",(owner,key)).fetchone() is not None

def request_archived(owner,key):
    from contextlib import closing
    with closing(readonly()) as db:return _archived_request(db,owner,key)

def append(owner,conversation,key,user,assistant,created=None):
 with connect() as d:
  d.execute('BEGIN IMMEDIATE')
  if _archived_request(d,owner,key):return
  s=session(d,owner,conversation)
  r=d.execute('INSERT OR IGNORE INTO turns(id,owner,conversation,generation,request_key,user,assistant,created) VALUES(?,?,?,?,?,?,?,?)',(next_archive_id(d),owner,conversation,s['generation'],key,user,assistant,now() if created is None else created))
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


def recent_turns(owner, conversation, limit=5, *, read_only=False):
    """Read whole completed turns from the current generation, regardless of old summaries."""
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("invalid recent turn limit")
    from contextlib import closing
    with closing(readonly() if read_only else connect()) as db, db:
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


def search_archive(owner, request, *, ceiling=None):
    """Read-only literal/fuzzy keyword lookup over immutable, completed L4 turns."""
    import re, unicodedata
    from contextlib import closing
    from system_clock import stamp
    if not isinstance(request,dict) or set(request)!={"query","match","mode","offset"}:
        raise ValueError("invalid_l4_search")
    query,match,mode,offset=(request[k] for k in ("query","match","mode","offset"))
    if (not isinstance(query,str) or not 1<=len(query.strip())<=80
        or match not in ("exact","fuzzy") or mode not in ("time","content","both")
        or type(offset) is not int or not 0<=offset<=100):
        raise ValueError("invalid_l4_search")
    query=query.strip()
    terms=[query]
    if match=="fuzzy":
        words=re.findall(r"[\w]+",query)
        terms=list(dict.fromkeys(w for w in words if w))
        # Character bigrams support Chinese partial matching without new dependencies.
        for w in words:
            if re.search(r"[\u3400-\u9fff]",w):
                terms.extend(w[i:i+2] for i in range(len(w)-1))
        terms=list(dict.fromkeys(terms))[:24] or [query]
    terms=[t.lower() for t in terms]
    # SQLite is opened read-only, including its schema. No FTS rebuild or L4 write.
    path=ROOT/'context.sqlite'
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        import time
        deadline=time.monotonic()+1.5
        db.set_progress_handler(lambda: int(time.monotonic()>=deadline),1000)
        db.execute("BEGIN")
        if ceiling is None:
            ceiling=db.execute("SELECT coalesce(max(id),0) FROM turns WHERE owner=? AND assistant IS NOT NULL",(owner,)).fetchone()[0]
        if type(ceiling) is not int or ceiling<0:raise ValueError("invalid_l4_ceiling")
        expr=" + ".join("(CASE WHEN instr(lower(user),?)>0 OR instr(lower(assistant),?)>0 THEN 1 ELSE 0 END)" for _ in terms)
        params=[v for t in terms for v in (t,t)]
        minimum=1 if match=="exact" else max(1,(len(terms)+2)//3)
        sql="WITH hits AS (SELECT id,created,user,assistant,("+expr+") AS score FROM turns WHERE owner=? AND id<=? AND assistant IS NOT NULL) SELECT id,created,user,assistant,score,count(*) OVER() AS total FROM hits WHERE score>=? ORDER BY score DESC,id DESC LIMIT 5 OFFSET ?"
        records=db.execute(sql,(*params,owner,ceiling,minimum,offset)).fetchall()
        results=[];oversized=0
        total=records[0]["total"] if records else None
        if total is None:
            total=db.execute("WITH hits AS (SELECT ("+expr+") AS score FROM turns WHERE owner=? AND id<=? AND assistant IS NOT NULL) SELECT count(*) FROM hits WHERE score>=?",(*params,owner,ceiling,minimum)).fetchone()[0]
        for row in records:
            # Internal ID is a stable read-only evidence locator, not a model-created fact.
            item={"turn_id":row["id"]}
            if mode in ("time","both"):item["created_utc"]=stamp(row["created"])
            if mode in ("content","both"):
                item.update(user=row["user"],assistant=row["assistant"])
            if len(json.dumps(results+[item],ensure_ascii=False).encode())>6000:
                # Do not silently truncate an original quotation or lose pagination.
                oversized+=1
                item={"turn_id":row["id"],"content_omitted":"result_budget"}
                if mode in ("time","both"):item["created_utc"]=stamp(row["created"])
            if len(json.dumps(results+[item],ensure_ascii=False).encode())>6400:
                break
            results.append(item)
        consumed=len(results)
        return {"ceiling":ceiling,"query":query,"match":match,"mode":mode,"offset":offset,
                "total":total,"results":results,"omitted_content":oversized,
                "next_offset":offset+consumed if consumed and offset+consumed<total and offset+consumed<=100 else None,
                "page_limit_reached":bool(offset+consumed<total and offset+consumed>100)}

def l31_batch_snapshot(db, owner, conversation, *, watermark, through=None):
    """Snapshot raw active turns; use confirmed legacy transfer receipts as the migration baseline.
    New receipts must only become visible after a fully confirmed summary commit.
    The caller owns the read transaction and must verify the existing authorization/settings.
    """
    if type(watermark) is not int or watermark < 0:
        raise ValueError("invalid L3.1 watermark")
    state = db.execute("SELECT generation,revision FROM sessions WHERE owner=? AND conversation=?",
                       (owner,conversation)).fetchone()
    if state is None:
        return {"generation":0,"revision":0,"pending":[],"protected":[]}
    if through is not None and (type(through) is not int or through < 1):
        raise ValueError("invalid batch boundary")
    protected = list(reversed([dict(r) for r in db.execute(
        "SELECT id,user,assistant FROM turns WHERE owner=? AND conversation=? AND generation=? "
        "AND assistant IS NOT NULL AND (? IS NULL OR id<=?) ORDER BY id DESC LIMIT 5",
        (owner,conversation,state["generation"],through,through))]))
    pending=[]
    if len(protected)==5:
        table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l32_transfer_receipts'").fetchone()
        not_transferred = (" AND NOT EXISTS (SELECT 1 FROM l32_transfer_receipts r "
                           "WHERE r.owner=t.owner AND r.turn_id=t.id)") if table else ""
        pending=[dict(r) for r in db.execute(
            "SELECT t.id,t.user,t.assistant FROM turns t WHERE t.owner=? AND t.conversation=? "
            "AND t.generation=? AND t.assistant IS NOT NULL AND t.id>? AND t.id<?"
            +not_transferred+" ORDER BY t.id",
            (owner,conversation,state["generation"],watermark,protected[0]["id"]))]
    return {"generation":state["generation"],"revision":state["revision"],
            "pending":pending,"protected":protected}


def l31_batch_measure(snapshot, episodic_count, count_text):
    """Count only eligible older raw turns and the current L3.2 corpus."""
    if type(episodic_count) is not int or episodic_count < 0:
        raise ValueError("invalid L3.2 count")
    return episodic_count + sum(count_text(r["user"])+count_text(r["assistant"])
                                for r in snapshot["pending"])

def l31_active_snapshot(owner, conversation, *, epoch=None):
    """Read active raw context without making a change to the archive or opt-in."""
    from contextlib import closing
    with closing(readonly()) as db, db:
        db.execute("BEGIN")
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auto_memory_settings'").fetchone()
        setting=db.execute("SELECT enabled,grant_epoch,watermark FROM auto_memory_settings WHERE owner=?",(owner,)).fetchone() if exists else None
        enabled=bool(setting and setting["enabled"] and (epoch is None or setting["grant_epoch"]==epoch))
        snapshot=l31_batch_snapshot(db,owner,conversation,watermark=setting["watermark"] if enabled else 0)
        if not enabled:
            snapshot["pending"]=[]
        snapshot["enabled"]=enabled
        return snapshot



def next_archive_id(db):
    """Shared ID namespace; never reuse identifiers sealed in an offline archive."""
    floor=0
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l4_archive_floor'").fetchone():
        floor=db.execute("SELECT coalesce(max(last_id),0) FROM l4_archive_floor").fetchone()[0]
    return db.execute("SELECT max(coalesce((SELECT max(id) FROM turns),0),coalesce((SELECT max(id) FROM l33_archive),0),?)+1",(floor,)).fetchone()[0]


def l33_read(db,owner):
    row=db.execute("SELECT content,created,updated,revision FROM l33_current WHERE owner=?",(owner,)).fetchone()
    return dict(row) if row else {"content":"","created":None,"updated":None,"revision":0}


def l33_replace(db,owner,content,expected_revision,operation_id,*,timestamp=None):
    """Storage primitive only; call from the authorized DS-only execution path.
    Caller owns BEGIN IMMEDIATE and commits/rolls back as a unit.
    """
    if not db.in_transaction:raise RuntimeError("transaction required")
    if not isinstance(content,str) or type(expected_revision) is not int or expected_revision<0 or not isinstance(operation_id,str) or not operation_id:
        raise ValueError("invalid note operation")
    fingerprint=hashlib.sha256(json.dumps([content,expected_revision],ensure_ascii=False).encode()).hexdigest()
    prev=db.execute("SELECT fingerprint,receipt FROM l33_operations WHERE owner=? AND operation_id=?",(owner,operation_id)).fetchone()
    if prev:
        if prev["fingerprint"]!=fingerprint:raise PermissionError("note operation conflict")
        return json.loads(prev["receipt"])
    current=l33_read(db,owner)
    if current["revision"]!=expected_revision:raise PermissionError("note revision changed")
    archived_id=None
    if current["content"]==content:
        receipt={"changed":False,"revision":current["revision"],"archived_id":None}
    else:
        t=now() if timestamp is None else timestamp
        if current["updated"] is not None and t<current["updated"]:raise ValueError("note clock reversed")
        if current["content"]:
            archived_id=next_archive_id(db)
            db.execute("INSERT INTO l33_archive VALUES(?,?,?,?,?,?,?)",
                       (archived_id,owner,current["content"],current["created"],current["updated"],t,current["revision"]))
        created=(current["created"] if current["content"] else t) if content else None
        db.execute("INSERT INTO l33_current VALUES(?,?,?,?,?) ON CONFLICT(owner) DO UPDATE SET "
                   "content=excluded.content,created=excluded.created,updated=excluded.updated,revision=excluded.revision",
                   (owner,content,created,t,expected_revision+1))
        receipt={"changed":True,"revision":expected_revision+1,"archived_id":archived_id}
    db.execute("INSERT INTO l33_operations VALUES(?,?,?,?)",(owner,operation_id,fingerprint,json.dumps(receipt)))
    return receipt
