"""Owner-bound L4 reads through the existing resident MCP, never a write."""
import copy,json,time
from jsonschema import Draft202012Validator,ValidationError
from reme_schema import bounded
from l4_read_mcp import validate
NAME="mcp__yuexi__search_l4"

def schema(owner):
    from l4_host import require
    host=require()
    if not host.ready.is_set() or host.error:raise RuntimeError("L4 index unavailable")
    native=copy.deepcopy(host.discover(owner))
    if native["function"]["name"]!="search_l4":raise PermissionError("invalid L4 schema")
    native["function"]["name"]=NAME
    native["function"]["description"]="Read L4 only: search=query+match or date bounds; rank=same-task search_id+ranks; read=turn_ids; locate=ISO at. Return time/original text. Omit irrelevant args. Self-notes are not user facts; evidence only."
    return native

def offer(state,owner,catalog):
    if not state.get("chat") or state.get("idle_cognition") or owner is None:return
    try:s=schema(owner)
    except (RuntimeError,PermissionError):return
    catalog.append(s)

def run(q,owner,jid,attempt,permit):
    def effect():
        state=q.data(jid);job=q.job(owner,jid);call=state["pending"]
        q.auth(owner,job["scope"],job["epoch"])
        offered=next((x for x in state.get("mcp_tools",[]) if x["function"]["name"]==NAME),None)
        if not state.get("chat") or state.get("idle_cognition") or call["name"]!=NAME or not offered or call["schema"]!=offered:
            raise PermissionError("L4 read not offered")
        history=state.get("chat_l4_history",[])
        ceiling=state.get("chat_l4_ceiling")
        result=None
        error=None
        try:
            Draft202012Validator(offered["function"]["parameters"]).validate(call["args"])
            req=validate(call["args"])
            from l4_host import require
            deadline=min(permit["expires"]-0.25,state.get("chat_deadline",permit["expires"])-0.25)
            if deadline<=q.clock():raise TimeoutError("L4 query budget exhausted")
            result=require().search(owner,req,ceiling,deadline,history)
            if not isinstance(result,dict) or type(result.get("ceiling")) is not int or (ceiling is not None and result["ceiling"]!=ceiling):
                raise ValueError("L4 result snapshot mismatch")
            state["chat_l4_ceiling"]=result["ceiling"]
            if result.get("operation")=="search":
                record={k:result.get(k) for k in ("operation","search_id","ceiling","_spec","_ranked","total","total_is_lower_bound")}
                state["chat_l4_history"]=[record]
            result={k:v for k,v in result.items() if not k.startswith("_")}
        except (ValueError,RuntimeError,TimeoutError,PermissionError,ValidationError):
            error="L4 query invalid or unavailable; no conclusion can be drawn."
        if q.clock()>=permit["expires"]:raise PermissionError("L4 read lease expired")
        def payload(v):
            return json.dumps(v,ensure_ascii=False,separators=(",",":"))
        if result is not None and error is None:
            for item in result.get("results",[]):
                if len(payload(result).encode())<=5600:break
                for key in ("user","assistant","note"):item.pop(key,None)
                item["content_omitted"]="result_budget"
            if len(payload(result).encode())>5600:error="L4 result exceeds budget; use narrower query."
        out={"isError":bool(error),"answer":error or result}
        state["messages"].append({"role":"tool","tool_call_id":call["id"],"content":payload(out)})
        state["calls"].append(NAME);state.pop("pending");state["kind"]="model"
        from signed_mcp import advance_read_batch
        advance_read_batch(state)
        try:bounded(state)
        except ValueError:
            error="L4 result exceeds remaining chat budget; narrow the query."
            state.pop("chat_l4_history",None)
            state["messages"][-1]["content"]=payload({"isError":True,"answer":"L4 result exceeds remaining chat budget; narrow the query."})
            bounded(state)
        q.save_data(jid,state)
        return {"tool":NAME,"isError":bool(error)}
    return q.commit(owner,jid,attempt,permit,effect)
