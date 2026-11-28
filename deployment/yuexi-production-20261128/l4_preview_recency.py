"""L3.2 dates only: no timers, scores or extra model calls."""
import hashlib,json,re
from system_clock import stamp
from contextlib import closing
import context_store
from memory_layer_policy import EPISODIC_FILENAME

HEADER="# L3.2 短期记忆"
LINE=re.compile(r"^- \[(unknown|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\] (.+)$")
HIT=re.compile(r"^========== (?:workspace/)?digest/(auto-[a-f0-9]{32}\.md):\d+-\d+ \[[^\n]*\] ==========\s*$",re.M)

def key(text):
    return hashlib.sha256(text.encode()).hexdigest()

def document_key(text):
    return key("document\0"+text)

def entries(text):
    if not text.startswith(HEADER+"\n"):
        return None
    result=[]
    for line in text.splitlines()[1:]:
        if not line.strip():continue
        m=LINE.fullmatch(line)
        if not m:return None
        result.append((m[1],m[2],line))
    return result or None

def ledger(db):
    db.execute("""CREATE TABLE IF NOT EXISTS l32_last_access(
      owner TEXT NOT NULL, entry TEXT NOT NULL, last_access REAL NOT NULL,
      PRIMARY KEY(owner,entry))""")

def access_snapshot(owner,keys):
    if not keys:return {}
    with closing(context_store.readonly()) as db,db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l32_last_access'").fetchone():
            return {k:0 for k in set(keys)}
        return {k:float(row[0]) if (row:=db.execute(
            "SELECT last_access FROM l32_last_access WHERE owner=? AND entry=?",(owner,k)).fetchone()) else 0
                for k in set(keys)}

def collect(owner,docs):
    """Legacy summary has unknown time; raw turns use the original recorded time."""
    rows=[]
    keys=[]
    with closing(context_store.readonly()) as db:
        for name,text in docs.items():
            parsed=entries(text)
            if parsed:
                for date,body,line in parsed:
                    k=key(body);keys.append(k)
                    rows.append(dict(id="s"+str(len(rows)+1),text=body,last_used=date,entry=k, _compacted=True))
                continue
            date="unknown"
            try:
                raw=json.loads(text.split("\n\n",1)[1])
                tid=raw.get("turn_id")
                if type(tid)is int:
                    r=db.execute("SELECT created,user,assistant,conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,tid)).fetchone()
                    if r and all(raw.get(f)==r[f] for f in ("user","assistant","conversation","generation")):
                        date=stamp(r["created"])
            except (ValueError,IndexError,AttributeError,TypeError,OverflowError):pass
            k=document_key(text);keys.append(k)
            rows.append(dict(id="s"+str(len(rows)+1),text=text,last_used=date,entry=k))
    seen=access_snapshot(owner,keys)
    for row in rows:
        k=row.pop("entry",None)
        if k and seen.get(k,0):
            row["last_used"]=max(row["last_used"] if row["last_used"]!="unknown" else "",stamp(seen[k]))
    return rows,seen


# Only directly attributed quotations are eligible for deterministic validation.
QUOTE = re.compile(r'(?P<actor>用户|月汐)(?:明确)?(?:要求|表示|说|回复|提出|确认|原话(?:是|为)?)[：:\s]*“(?P<quote>[^”\r\n]{4,500})”(?P<link>\s*[（(]turn_id\s*[：:]\s*(?P<tid>[0-9]{1,12})[）)])?')
TURN = re.compile(r'\bturn_id\s*[：:]\s*([0-9]{1,12})(?![0-9])')

def quote_sources(owner, rows):
    """Read-only repair of exact attributed quote references; never guess."""
    proof = {}
    prepared = []
    with closing(context_store.readonly()) as db:
        for row in rows:
            text = row["text"]
            direct = {}
            raw = None
            if text.startswith("# 自动转存对话（原文资料）\n\n"):
                try:
                    candidate=json.loads(text.split("\n\n",1)[1])
                    tid=candidate.get("turn_id")
                    if type(tid) is int:
                        saved=db.execute("SELECT user,assistant,conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,tid)).fetchone()
                        if saved and all(candidate.get(k)==saved[k] for k in ("user","assistant","conversation","generation")):
                            raw=(tid,saved["user"],saved["assistant"])
                except (ValueError,TypeError,AttributeError):pass
            changed={}
            if raw is None:
                def fix(m):
                    if not m["tid"]:
                        return m[0]
                    role="user" if m["actor"]=="用户" else "assistant"
                    quote=m["quote"]
                    tid=int(m["tid"])
                    r=db.execute("SELECT user,assistant,conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,tid)).fetchone()
                    if not r:
                        raise ValueError("unverified_quote_turn")
                    actual=tid
                    if quote not in r[role]:
                        found=db.execute(f"SELECT id FROM turns WHERE owner=? AND conversation=? AND generation=? AND assistant IS NOT NULL AND instr({role},?)>0 ORDER BY id LIMIT 2",(owner,r["conversation"],r["generation"],quote)).fetchall()
                        if len(found)!=1:
                            raise ValueError("ambiguous_quote_turn")
                        actual=found[0]["id"]
                        changed[tid]=actual
                    direct.setdefault((role,quote),set()).add(actual)
                    return m[0][:m.start("link")-m.start()]+"（turn_id: "+str(actual)+"）"
                # Do not assume a loose reference to an erroneous ID refers to the same event.
                pieces=[];cursor=0
                for m in QUOTE.finditer(text):
                    pieces.append((text[cursor:m.start()],False))
                    pieces.append((fix(m),True))
                    cursor=m.end()
                pieces.append((text[cursor:],False))
                text="".join(part if verified else TURN.sub(lambda m:"历史轮次编号待核实" if int(m[1]) in changed else m[0],part) for part,verified in pieces)
            proof[row["id"]]={"quotes":direct,"raw":raw}
            prepared.append({**row,"text":text})
    return prepared,proof

def bind_quotes(text,sources,proof,l4=()):
    """Attach exact source IDs in program code, not from model-generated IDs."""
    def bind(m):
        role="user" if m["actor"]=="用户" else "assistant"
        quote=m["quote"]
        verified=set()
        for sid in sources:
            record=proof[sid]
            verified.update(record["quotes"].get((role,quote),()))
            raw=record["raw"]
            if raw and quote in raw[1 if role=="user" else 2]:
                verified.add(raw[0])
        for record in l4:
            if quote in record[role]:verified.add(record["turn_id"])
        if len(verified)==1:
            start=m.start("link")-m.start() if m["link"] else len(m[0])
            return m[0][:start]+"（turn_id: "+str(next(iter(verified)))+"）"
        if m["tid"] or l4:
            raise ValueError("unverified_output_quote_turn")
        return m[0]
    return QUOTE.sub(bind,text)


def render(items,rows,*,quote_proof=None,l4_evidence=None):
    if not isinstance(items,list) or not items or len(items)>120:
        raise ValueError("invalid_recency_entries")
    known={r["id"]:r for r in rows}
    lines=[]
    for item in items:
        allowed={"text","sources"} if l4_evidence is None else {"text","sources","l4_turn_ids"}
        if not isinstance(item,dict) or set(item)!=allowed:
            raise ValueError("invalid_recency_entry")
        text=item["text"];sources=item["sources"]
        if not isinstance(text,str) or not text.strip() or "\n" in text or "\r" in text or len(text.encode())>3000:
            raise ValueError("invalid_recency_text")
        if not isinstance(sources,list) or not sources or any(not isinstance(s,str) or s not in known for s in sources):
            raise ValueError("invalid_recency_sources")
        cited=[l4_evidence[i] for i in item.get("l4_turn_ids",[])] if l4_evidence is not None else []
        if quote_proof is not None:
            text=bind_quotes(text,sources,quote_proof,cited)
            if len(text.encode())>3000:raise ValueError("invalid_recency_text")
        # Inherited metadata is verified separately; it is never newly read raw evidence.
        provenance={}
        for sid in sources:
            for record in known[sid].get("l4_inherited",[]):
                provenance[record["turn_id"]]=record["created_utc"]
        for record in cited:
            tid=record["turn_id"]; created=record["created_utc"]
            if tid in provenance and provenance[tid]!=created:
                raise ValueError("l4_inherited_conflict")
            provenance[tid]=created
        if "【L4依据：" in text:
            raise ValueError("model_supplied_l4_marker")
        if provenance:
            text += "【L4依据："+"；".join("#"+str(tid)+"（记录时间 "+created+"）" for tid,created in sorted(provenance.items(),key=lambda item:(item[1],item[0])))+"】"
            if len(text.encode())>3000:raise ValueError("invalid_recency_text")
        dates=[known[s]["last_used"] for s in sources if known[s]["last_used"]!="unknown"]
        date=max(dates) if dates else "unknown"
        lines.append("- ["+date+"] "+text.strip())
    return HEADER+"\n\n"+"\n".join(dict.fromkeys(lines))+"\n"

