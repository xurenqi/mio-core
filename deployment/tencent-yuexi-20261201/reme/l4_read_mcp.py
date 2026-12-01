"""Private read-only L4 navigation."""
import json,hashlib,math,asyncio
from contextlib import closing,redirect_stdout
from datetime import datetime,timezone
from typing import Literal
from mcp.server.fastmcp import FastMCP
import context_store
from system_clock import BEIJING, absolute, beijing, beijing_absolute
from l4_native_modes import date_bounds

def ts(v):return datetime.fromtimestamp(v,timezone.utc).isoformat().replace("+00:00","Z")
def meta(r):
    if r is None:return None
    result={"turn_id":r["id"],"created_utc":ts(r["created"]),"created_beijing":beijing(r["created"]),"conversation":r["conversation"]}
    if r["source_kind"]=="l33_note":
        result.update(source_kind="l33_note",note_created_utc=ts(r["note_created"]),
                      updated_utc=ts(r["created"]),archived_utc=ts(r["archived_at"]),note_created_beijing=beijing(r["note_created"]),
                      updated_beijing=beijing(r["created"]),archived_beijing=beijing(r["archived_at"]),revision=r["note_revision"])
    return result
def size(v):return len(json.dumps(v,ensure_ascii=False,separators=(",",":")).encode())
BASE=" FROM l4_records WHERE owner=? AND assistant IS NOT NULL AND id<=?"
META_FIELDS="id,created,conversation,source_kind,note_created,note_revision,archived_at"
FIELDS=META_FIELDS+",user,assistant"
KEYS={"operation","query","match","mode","sort","start_date","end_date","at","search_id","ranks","turn_ids"}
LOCAL_DATES=("start_date_beijing","end_date_beijing")
KEYS.update((*LOCAL_DATES,"at_beijing"))
def query_bounds(spec):
    if any(spec.get(k) is not None for k in LOCAL_DATES):
        if any(spec.get(k) is not None for k in ("start_date","end_date")):
            raise ValueError("mixed_l4_date_zones")
        return date_bounds(*(spec.get(k) for k in LOCAL_DATES),zone=BEIJING)
    return date_bounds(spec.get("start_date"),spec.get("end_date"))

def locate_time(req):
    if req.get("at_beijing") is None:
        return absolute(req.get("at"))
    if req.get("at") is not None:raise ValueError("mixed_l4_locate_zones")
    return beijing_absolute(req["at_beijing"])

def validate(req):
    if set(req)-KEYS:raise ValueError("unknown_l4_argument")
    op=req.get("operation","search");q=req.get("query","");m=req.get("match","hybrid");mode=req.get("mode","both");sort=req.get("sort","relevance")
    if op not in ("search","locate","rank","read") or m not in ("exact","fuzzy","semantic","hybrid","date") or mode not in ("time","content","both") or sort not in ("relevance","latest","earliest"):raise ValueError("invalid_l4_operation")
    if not isinstance(q,str) or len(q.strip())>160:raise ValueError("invalid_l4_query")
    if op=="search":
        query_bounds(req)
        if (m!="date" and not q.strip()) or (m=="date" and (q.strip() or not any(req.get(k) is not None for k in ("start_date","end_date",*LOCAL_DATES)))):raise ValueError("invalid_l4_query")
        if any(req.get(k) is not None for k in ("search_id","ranks","turn_ids","at","at_beijing")):raise ValueError("invalid_l4_query")
    elif op=="locate":
        locate_time(req)
        if q or any(req.get(k) is not None for k in ("search_id","ranks","turn_ids","start_date","end_date",*LOCAL_DATES)):raise ValueError("invalid_l4_locate")
    else:
        vals=req.get("ranks" if op=="rank" else "turn_ids")
        if not isinstance(vals,list) or not 1<=len(vals)<=5 or any(type(v) is not int or not 1<=v<=9223372036854775807 for v in vals) or len(set(vals))!=len(vals):raise ValueError("invalid_l4_selection")
        if q or any(req.get(k) is not None for k in ("at","at_beijing","start_date","end_date",*LOCAL_DATES,"turn_ids" if op=="rank" else "ranks")):raise ValueError("invalid_l4_selection")
        if op=="rank":
            sid=req.get("search_id")
            if not isinstance(sid,str) or len(sid)!=32:raise ValueError("invalid_l4_search_id")
        elif req.get("search_id") is not None:raise ValueError("invalid_l4_selection")
    return dict(operation=op,query=q.strip(),match=m if op=="search" else "hybrid",mode="time" if op=="locate" else mode,sort=sort if op=="search" else "relevance",**{k:req.get(k) for k in ("start_date","end_date",*LOCAL_DATES,"at","at_beijing","search_id","ranks","turn_ids")})
def search_filter(spec,base,args):
    lo,hi=query_bounds(spec)
    if lo is not None:base+=" AND created>=?";args.append(lo)
    if hi is not None:base+=" AND created<?";args.append(hi)
    if spec["match"]=="exact":
        base+=" AND (instr(lower(user),lower(?))>0 OR instr(lower(assistant),lower(?))>0)"
        args.extend([spec["query"],spec["query"]])
    return base,args
def order(spec):return "created ASC,id ASC" if spec["sort"]=="earliest" else "created DESC,id DESC"
def edge(db,base,args,latest):
    return meta(db.execute("SELECT "+META_FIELDS+base+" ORDER BY created "+("DESC,id DESC" if latest else "ASC,id ASC")+" LIMIT 1",args).fetchone())
def pack(rows,mode):
    results=[]
    for row,rank,score in rows:
        item=meta(row)
        if rank is not None:item["rank"]=rank
        if score is not None:item["score"]=score
        if mode!="time":
            if row["source_kind"]=="l33_note":item["note"]=row["assistant"]
            else:item.update(user=row["user"],assistant=row["assistant"])
            if size(results+[item])>4400:
                item.pop("user",None);item.pop("assistant",None);item.pop("note",None);item["content_omitted"]="result_budget"
        results.append(item)
    return results

async def execute(owner,req,ceiling,index,history):
    req=validate(req);op=req["operation"];mode=req["mode"]
    if index.owner!=owner or index.archive!=context_store.ROOT.resolve()/"context.sqlite":raise PermissionError("l4_index_scope_mismatch")
    with closing(index.connect()) as db:
        db.execute("BEGIN")
        if ceiling is None:ceiling=db.execute("SELECT coalesce(max(id),0) FROM l4_records WHERE owner=? AND assistant IS NOT NULL",(owner,)).fetchone()[0]
        base=BASE;args=[owner,ceiling]
        overview={"scope":"task_snapshot","total_turns":db.execute("SELECT count(*)"+base,args).fetchone()[0],"max_turn_id":ceiling,"latest":edge(db,base,args,True)}
        out={"operation":op,"ceiling":ceiling,"archive":overview,"results":[]}
        if op=="locate":
            t=locate_time(req)
            target=ts(t)
            # SQLite stores floating-point fractions beyond the wire's ISO microseconds.
            # Resolve the exact bucket by the same formatter used to display evidence.
            nearby=db.execute("SELECT "+META_FIELDS+base+" AND created BETWEEN ? AND ? ORDER BY id",[*args,t-0.000002,t+0.000002])
            matched=[row for row in nearby if ts(row["created"])==target]
            lower=min((row["created"] for row in matched),default=t)
            upper=max((row["created"] for row in matched),default=t)
            count=len(matched)
            out.update(at_utc=target,at_beijing=beijing(t),exact_count=count,exact_match=bool(count),exact_truncated=count>5,
                results=[meta(row) for row in matched[:5]],
                previous=edge(db,base+" AND created<?",[*args,lower],True),next=edge(db,base+" AND created>?",[*args,upper],False))
            return out
        if op=="read":
            ids=req["turn_ids"];rows={r["id"]:r for r in db.execute("SELECT "+FIELDS+base+" AND id IN ("+",".join("?" for _ in ids)+")",[*args,*ids])}
            out.update(results=pack([(rows[k],None,None) for k in ids if k in rows],mode),missing_turn_ids=[k for k in ids if k not in rows])
            return out
        if op=="rank":
            prior=next((x for x in history if x.get("search_id")==req["search_id"] and x.get("operation")=="search"),None)
            if prior is None or prior.get("ceiling")!=ceiling:raise ValueError("unknown_search_snapshot")
            spec=prior["_spec"];ranked=prior.get("_ranked");total=prior["total"];bounded=prior["total_is_lower_bound"]
            ranks=req["ranks"]
        else:
            spec={k:req.get(k) for k in ("query","match","start_date","end_date","sort")}
            spec.update({k:req[k] for k in LOCAL_DATES if req[k] is not None})
            ranked=None;total=None;bounded=False;ranks=list(range(1,6))
        filtered,params=search_filter(spec,base,list(args))
        if spec["match"] in ("exact","date"):
            total=db.execute("SELECT count(*)"+filtered,params).fetchone()[0]
            first,last=edge(db,filtered,params,False),edge(db,filtered,params,True)
            selected=[]
            for k in ranks:
                if k<=total:
                    r=db.execute("SELECT "+FIELDS+filtered+" ORDER BY "+order(spec)+" LIMIT 1 OFFSET ?",[*params,k-1]).fetchone()
                    if r is None:raise RuntimeError("l4_source_mismatch")
                    selected.append((r,k,None))
            scope="all_matching_rows"
        else:
            if op=="search":
                hits=await index.rank(spec["query"],spec["match"],ceiling,spec["start_date"],spec["end_date"],105,details=True,
                                      **({"bounds":query_bounds(spec)} if any(k in spec for k in LOCAL_DATES) else {}))
                ranked=[[k,score if math.isfinite(score) else None] for k,score in hits];total=len(ranked);bounded=total==105
            ids=[x[0] for x in ranked]
            metadata={}
            if ids:
                metadata={r["id"]:r for r in db.execute("SELECT "+META_FIELDS+filtered+" AND id IN ("+",".join("?" for _ in ids)+")",[*params,*ids])}
                if set(metadata)!=set(ids):raise RuntimeError("l4_source_mismatch")
            if op=="search" and spec["sort"]!="relevance":
                ranked.sort(key=lambda x:(metadata[x[0]]["created"],x[0]),reverse=spec["sort"]=="latest")
            ordered=sorted(metadata.values(),key=lambda r:(r["created"],r["id"]))
            first,last=(meta(ordered[0]),meta(ordered[-1])) if ordered else (None,None)
            selected=[]
            for k in ranks:
                if k<=total:
                    tid,score=ranked[k-1]
                    row=db.execute("SELECT "+FIELDS+base+" AND id=?",[*args,tid]).fetchone()
                    if row is None:raise RuntimeError("l4_source_mismatch")
                    selected.append((row,k,score))
            scope="retrieved_candidates_only"
        sid=prior["search_id"] if op=="rank" else hashlib.sha256(json.dumps([ceiling,spec,ranked],sort_keys=True).encode()).hexdigest()[:32]
        out.update(search_id=sid,total=total,total_is_lower_bound=bounded,statistics_scope=scope,earliest_match=first,latest_match=last,sort=("latest" if spec["match"] in ("exact","date") and spec["sort"]=="relevance" else spec["sort"]),match=spec["match"],results=pack(selected,mode))
        if op=="search":out.update(_spec=spec,_ranked=ranked,next_rank=6 if total>5 else None)
        else:out["unavailable_ranks"]=[k for k in ranks if k>total]
        return out

def make_server(owner,ceiling,index,history=()):
    server=FastMCP("l4_archive_readonly")
    lock=asyncio.Lock()
    @server.tool()
    async def search_l4(query:str="",match:Literal["exact","fuzzy","semantic","hybrid","date"]="hybrid",mode:Literal["time","content","both"]="both",start_date:str|None=None,end_date:str|None=None,operation:Literal["search","locate","rank","read"]="search",sort:Literal["relevance","latest","earliest"]="relevance",at:str|None=None,search_id:str|None=None,ranks:list[int]|None=None,turn_ids:list[int]|None=None,start_date_beijing:str|None=None,end_date_beijing:str|None=None,at_beijing:str|None=None)->dict:
        """Read-only L4. Display *_beijing directly as UTC+8; *_utc is canonical evidence. For Beijing inclusive calendar dates use start_date_beijing/end_date_beijing instead of UTC dates. For Beijing local clock time use at_beijing (ISO date and time without offset) instead of at. Do not mix inputs. search: query+match, optional inclusive UTC dates; date requires empty query. sort=relevance/latest/earliest (native semantic/BM25/hybrid time sorting within retrieved candidates). Returns archive metadata and first 5 matches; native scores are not comparable across modes. rank: search_id from this task and 1-5 one-based ranks, no query; read: 1-5 turn_ids. locate: offset-aware ISO timestamp at, exact matches and strict previous/next timestamps, metadata only. Every result includes time, turn_id, conversation; archived L3.3 self-notes have source_kind=l33_note, note text and version timestamps, not user dialogue; mode=time metadata only, content/both original text. Oversized content explicitly omitted. Omit irrelevant parameters or use null; never send empty arrays or empty strings as placeholders for at, search_id, ranks or turn_ids. Search requires a nonempty query except date mode, which requires at least one date boundary and empty query. For read, omit query/at/search_id/ranks/dates; for rank omit query/at/turn_ids/dates. No write or sync."""
        req=dict(query=query,match=match,mode=mode,start_date=start_date,end_date=end_date,operation=operation,sort=sort,at=at,search_id=search_id,ranks=ranks,turn_ids=turn_ids,start_date_beijing=start_date_beijing,end_date_beijing=end_date_beijing,at_beijing=at_beijing)
        async with lock:return await execute(owner,req,ceiling,index,history)
    return server
