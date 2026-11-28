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
    with closing(context_store.connect()) as db,db:
        ledger(db)
        return {k:float(row[0]) if (row:=db.execute(
            "SELECT last_access FROM l32_last_access WHERE owner=? AND entry=?",(owner,k)).fetchone()) else 0
                for k in set(keys)}

def collect(owner,docs):
    """Legacy summary has unknown time; raw turns use the original recorded time."""
    rows=[]
    keys=[]
    with closing(context_store.connect()) as db:
        for name,text in docs.items():
            parsed=entries(text)
            if parsed:
                for date,body,line in parsed:
                    k=key(body);keys.append(k)
                    rows.append(dict(id="s"+str(len(rows)+1),text=body,last_used=date,entry=k))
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

def render(items,rows):
    if not isinstance(items,list) or not items or len(items)>120:
        raise ValueError("invalid_recency_entries")
    known={r["id"]:r for r in rows}
    lines=[]
    for item in items:
        if not isinstance(item,dict) or set(item)!={"text","sources"}:
            raise ValueError("invalid_recency_entry")
        text=item["text"];sources=item["sources"]
        if not isinstance(text,str) or not text.strip() or "\n" in text or "\r" in text or len(text.encode())>3000:
            raise ValueError("invalid_recency_text")
        if not isinstance(sources,list) or not sources or any(not isinstance(s,str) or s not in known for s in sources):
            raise ValueError("invalid_recency_sources")
        dates=[known[s]["last_used"] for s in sources if known[s]["last_used"]!="unknown"]
        date=max(dates) if dates else "unknown"
        lines.append("- ["+date+"] "+text.strip())
    return HEADER+"\n\n"+"\n".join(dict.fromkeys(lines))+"\n"

