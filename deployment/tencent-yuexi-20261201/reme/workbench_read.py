"""Owner-scoped read models for the management workbench."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re

import context_store


def date_boundary(value):
    if value is None:
        return None
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
        raise ValueError("invalid date")
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()


def history(owner, epoch, req):
    layer=req["layer"]
    if set(req)!={"layer","action","before","query","start","end","conversation"}:
        raise ValueError("invalid history request")
    before=req["before"]
    query=req["query"]
    conversation=req["conversation"]
    if before is not None and (type(before) is not int or not 0<before<2**63):
        raise ValueError("invalid cursor")
    if not isinstance(query,str) or len(query)>120:
        raise ValueError("invalid query")
    if conversation is not None and (not isinstance(conversation,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",conversation)):
        raise ValueError("invalid conversation")
    start,end=map(date_boundary,(req["start"],req["end"]))
    if end is not None:
        end+=86400
    if start is not None and end is not None and start>=end:
        raise ValueError("invalid range")
    with closing(context_store.readonly()) as db,db:
        db.execute("BEGIN")
        sessions=[dict(r) for r in db.execute("""SELECT conversation,max(id) AS newest FROM l4_records
             WHERE owner=? AND assistant IS NOT NULL GROUP BY conversation ORDER BY newest DESC LIMIT 100""",(owner,))]
        clause="r.owner=? AND r.assistant IS NOT NULL"
        params=[owner]
        if layer=="L3.1":
            setting=db.execute("SELECT enabled,grant_epoch,watermark FROM auto_memory_settings WHERE owner=?",(owner,)).fetchone()
            active=bool(setting and setting["enabled"] and setting["grant_epoch"]==epoch)
            table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='l32_transfer_receipts'").fetchone()
            untransferred=" AND NOT EXISTS(SELECT 1 FROM l32_transfer_receipts p WHERE p.owner=r.owner AND p.turn_id=r.id)" if table else ""
            clause+="""
              AND r.source_kind='dialogue'
              AND r.generation=(SELECT generation FROM sessions s WHERE s.owner=r.owner AND s.conversation=r.conversation)
              AND ((SELECT count(*) FROM (SELECT 1 FROM turns newer
                   WHERE newer.owner=r.owner AND newer.conversation=r.conversation AND newer.generation=r.generation
                     AND newer.assistant IS NOT NULL AND newer.id>r.id LIMIT 5))<5"""
            if active:
                clause+=" OR (r.id>?"+untransferred+")"
                params.append(setting["watermark"])
            clause+=")"
        if before is not None:
            clause+=" AND r.id<?";params.append(before)
        if conversation is not None:
            clause+=" AND r.conversation=?";params.append(conversation)
        if query:
            clause+=" AND (instr(lower(r.user),lower(?))>0 OR instr(lower(r.assistant),lower(?))>0)"
            params.extend((query,query))
        if start is not None:
            clause+=" AND r.created>=?";params.append(start)
        if end is not None:
            clause+=" AND r.created<?";params.append(end)
        rows=[]
        size=len(json.dumps(sessions,ensure_ascii=False).encode())
        cursor=None
        for row in db.execute("SELECT r.id,r.conversation,r.user,r.assistant,r.created,r.source_kind FROM l4_records r WHERE "+clause+" ORDER BY r.id DESC LIMIT 11",params):
            item=dict(row)
            encoded=len(json.dumps(item,ensure_ascii=False).encode())
            if rows and (len(rows)==10 or size+encoded>13000):
                cursor=rows[-1]["id"];break
            if encoded>9500:
                item.update(user=None,assistant=None,omitted=True)
            rows.append(item);size+=min(encoded,9500)
    return {"state":"done","items":rows,"sessions":sessions,"next_before":cursor}


def usage(q, owner, req):
    if set(req)!={"layer","action","before"}:
        raise ValueError("invalid usage request")
    before=req["before"]
    if before is not None and (type(before) is not int or not 0<before<2**63):
        raise ValueError("invalid cursor")
    def empty():
        return dict(calls=0,input=0,output=0,hit=0,miss=0,cache_samples=0)
    def accumulate(t,s):
        t["calls"]+=1
        for field in ("input","output"):
            value=s.get(field)
            if type(value) is int and value>=0:
                t[field]+=value
        hit,miss=s.get("cache_hit"),s.get("cache_miss")
        if type(hit) is int and hit>=0 and type(miss) is int and miss>=0:
            t["cache_samples"]+=1
            t["hit"]+=hit
            t["miss"]+=miss
    totals=empty()
    by_provider={p:empty() for p in ("deepseek","qwen","configured")}
    page=[]
    cursor=None
    for row in q.db.execute("""SELECT j.rowid AS seq,j.id,j.state,json_extract(t.state_json,'$.model_usage') AS usage
           FROM jobs j JOIN task_data t ON t.job=j.id WHERE j.owner=?
           AND json_type(t.state_json,'$.model_usage')='array' ORDER BY j.rowid DESC""",(owner,)):
        samples=json.loads(row["usage"])
        if not samples:
            continue
        if before is None:
            for sample in samples:
                accumulate(totals,sample)
                provider=sample.get("provider")
                accumulate(by_provider[provider if provider in ("deepseek","qwen") else "configured"],sample)
        if before is not None and row["seq"]>=before:
            continue
        if len(page)==6:
            cursor=page[-1]["seq"]
            if before is not None:
                break
            continue
        fields=("provider","model","input","output","cache_hit","cache_miss","cache_hit_rate",
                "reported_cost","cost_currency","stage_started_at","stage_finished_at")
        page.append(dict(seq=row["seq"],id=row["id"],state=row["state"],
                         samples=[{k:s[k] for k in fields if k in s} for s in samples][-20:],
                         total_samples=len(samples)))
    while len(page)>1 and len(json.dumps(page,ensure_ascii=False).encode())>12500:
        page.pop();cursor=page[-1]["seq"]
    if before is None:
        for bucket in by_provider.values():
            known=bucket["hit"]+bucket["miss"]
            bucket["cache_hit_rate"]=bucket["hit"]/known if known else None
            bucket["cache_unknown_samples"]=bucket["calls"]-bucket["cache_samples"]
    return dict(state="done",items=page,next_before=cursor,totals=totals if before is None else None,
                by_provider=by_provider if before is None else None)

