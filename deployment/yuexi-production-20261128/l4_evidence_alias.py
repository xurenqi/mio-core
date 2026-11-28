"""Model-facing citation aliases; original evidence remains validated by l4_evidence."""
def aliases(proof):
    return {"EVIDENCE-%02d" % (i+1):tid for i,tid in enumerate(proof)}

def decode(items,allowed):
    if not isinstance(items,list):raise ValueError("invalid_recency_entries")
    output=[]
    for item in items:
        if not isinstance(item,dict) or not {"text","sources"}<=set(item):
            raise ValueError("invalid_recency_entry")
        if "l4_turn_ids" in item:raise ValueError("l4_reference_legacy_field")
        if set(item)-{"text","sources","evidence_refs"}:raise ValueError("invalid_recency_entry")
        refs=item.get("evidence_refs",[])
        if not isinstance(refs,list):raise ValueError("l4_reference_wrong_container")
        if len(refs)>15:raise ValueError("l4_reference_limit")
        if any(type(x) is not str for x in refs):raise ValueError("l4_reference_wrong_type")
        if len(set(refs))!=len(refs):raise ValueError("l4_reference_duplicate")
        if refs and not allowed:raise ValueError("l4_reference_without_full_read")
        if any(x not in allowed for x in refs):raise ValueError("l4_reference_unknown_alias")
        output.append({"text":item["text"],"sources":item["sources"],"l4_turn_ids":[allowed[x] for x in refs]})
    return output

def public_reply(item,seen,proof):
    reply={k:v for k,v in item.items() if k!="call_id" and not k.startswith("_")}
    rows=[]
    for r in reply["results"]:
        row=dict(r);tid=row.get("turn_id")
        if "user" in row and "assistant" in row and tid in proof:
            if tid not in seen.values():seen["EVIDENCE-%02d" % (len(seen)+1)]=tid
            row["evidence_ref"]=next(k for k,v in seen.items() if v==tid)
        rows.append(row)
    reply["results"]=rows
    reply["available_evidence_refs"]=list(seen)
    return reply
