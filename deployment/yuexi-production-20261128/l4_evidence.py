"""Deterministic provenance only: validate returned raw records and literal timestamps."""
import re,sqlite3,json
from contextlib import closing
import context_store
from l4_read_mcp import ts
from system_clock import absolute
from maintenance_lookup import snapshot
ISO=re.compile(r"(?<![0-9])(?:\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))?|\d{2}:\d{2}:\d{2}(?:\.\d+)?Z|(?:\d{4}年)?\d{1,2}月\d{1,2}日)(?![0-9])")
MARK="【L4依据："
def verified(owner,c):
    if not c["results"]:return {}
    ceiling,mark=snapshot(owner,c["ceiling"])
    if ceiling!=c["ceiling"] or mark!=c["snapshot"]:raise ValueError("l4_snapshot_changed")
    output={}
    with closing(sqlite3.connect((context_store.ROOT/"context.sqlite").resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        db.row_factory=sqlite3.Row;db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for batch in c["results"]:
            for r in batch["results"]:
                if "user" not in r or "assistant" not in r:continue
                row=db.execute("SELECT id,created,conversation,user,assistant FROM turns WHERE owner=? AND assistant IS NOT NULL AND id=? AND id<=?",(owner,r["turn_id"],ceiling)).fetchone()
                if row is None or any(row[k]!=r[k] for k in ("conversation","user","assistant")) or ts(row["created"])!=r["created_utc"]:raise ValueError("l4_evidence_mismatch")
                output[row["id"]]=dict(r)
    return output

def entries(items,rows,proof):
    if not isinstance(items,list):raise ValueError("invalid_recency_entries")
    known={r["id"]:r for r in rows}
    output=[]
    for item in items:
        if not isinstance(item,dict) or set(item)-{"text","sources","l4_turn_ids"} or not {"text","sources"}<=set(item):raise ValueError("invalid_recency_entry")
        text=item["text"];sources=item["sources"];ids=item.get("l4_turn_ids",[])
        if not isinstance(text,str) or not isinstance(sources,list) or not sources or any(not isinstance(s,str) or s not in known for s in sources):raise ValueError("invalid_recency_sources")
        if not isinstance(ids,list) or len(ids)>15 or any(type(i) is not int or i not in proof for i in ids) or len(set(ids))!=len(ids):raise ValueError("invalid_l4_evidence_reference")
        original="\n".join(known[s]["text"] for s in sources)
        if MARK in text and text not in original:raise ValueError("model_supplied_l4_marker")
        cited=[proof[i] for i in ids]
        record_times=cited+[r for sid in sources for r in known[sid].get("l4_inherited",[])]
        archive_text="\n".join(r["user"]+"\n"+r["assistant"] for r in cited)
        for value in ISO.findall(text):
            if value in original or value in archive_text:continue
            if len(value)==10:
                ok=any(r["created_utc"].startswith(value) for r in record_times)
            elif value[2:3]==":":
                ok=any(r["created_utc"].split("T",1)[1]==value for r in record_times)
            else:
                try:ok=any(absolute(value.replace(" ","T"))==absolute(r["created_utc"]) for r in record_times)
                except ValueError:ok=False
            if not ok:raise ValueError("unverified_l4_timestamp")
        # Program attaches source metadata; it is not a claim that the model's interpretation is true.
        output.append({"text":text,"sources":sources,"l4_turn_ids":ids})
    return output

# Only a complete suffix on a previously compacted entry is eligible.
INHERITED_ITEM=re.compile(r"#([1-9][0-9]*)（记录时间 ([^（）；]+)）")
def inherited(owner,rows):
    result=[]
    with closing(sqlite3.connect((context_store.ROOT/"context.sqlite").resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        db.row_factory=sqlite3.Row;db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for source in rows:
            row=dict(source); compacted=row.pop("_compacted",False)
            body=row["text"]
            if not compacted and body.startswith("# 自动转存对话（原文资料）\n\n"):
                try:
                    raw=json.loads(body.split("\n\n",1)[1]);tid=raw["turn_id"]
                    if type(tid) is not int or not 0<tid<=9223372036854775807:
                        raise ValueError("invalid raw source")
                    saved=db.execute("SELECT created,user,assistant,conversation,generation FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,tid)).fetchone()
                    if saved is None or any(raw.get(k)!=saved[k] for k in ("user","assistant","conversation","generation")):
                        raise ValueError("invalid raw source")
                except (ValueError,KeyError,TypeError,AttributeError) as exc:
                    raise ValueError("unverified_l32_raw_source") from exc
                row["l4_inherited"]=[{"turn_id":tid,"created_utc":ts(saved["created"])}]
            if not compacted or MARK not in body:
                result.append(row);continue
            if body.count(MARK)!=1 or not body.endswith("】"):
                raise ValueError("invalid_l4_inherited_marker")
            clean,marker=body.rsplit(MARK,1)
            if not clean.strip():raise ValueError("invalid_l4_inherited_marker")
            refs={}
            for part in marker[:-1].split("；"):
                match=INHERITED_ITEM.fullmatch(part)
                if not match:raise ValueError("invalid_l4_inherited_marker")
                tid=int(match[1]);created=match[2]
                if tid>9223372036854775807 or tid in refs:
                    raise ValueError("invalid_l4_inherited_marker")
                saved=db.execute("SELECT created FROM turns WHERE owner=? AND id=? AND assistant IS NOT NULL",(owner,tid)).fetchone()
                if saved is None or ts(saved["created"])!=created:
                    raise ValueError("l4_inherited_mismatch")
                refs[tid]=created
            row["text"]=clean
            row["l4_inherited"]=[{"turn_id":tid,"created_utc":created} for tid,created in refs.items()]
            result.append(row)
    return result
