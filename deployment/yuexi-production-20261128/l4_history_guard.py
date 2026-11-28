"""Conservative historical-state screening; never infer today's authority from memory."""
import re
STATE=re.compile(r"(?:本轮|当前|现在)(?:的)?(?:记忆工具|权限|授权|写入权限|工具权限|工具状态|工具可用性).{0,14}(?:只读|禁用|不可用|失效|到期|有效|可写|已开启|已关闭)")
HISTORICAL_QUOTE=re.compile(r"(?:^|[。；！？])\s*(?:此前|先前|当时|过去|历史记录中)[，,\s]*(?P<actor>用户|月汐)(?:曾)?(?:明确)?(?:表示|说|回复|提出|确认|要求|询问)[：:\s]*“(?P<quote>[^”\r\n]{4,500})”")
def _verified(role,quote,sources,proof,cited):
    for sid in sources:
        record=proof.get(sid,{})
        raw=record.get("raw")
        if raw and quote in raw[1 if role=="user" else 2]:return True
        if record.get("quotes",{}).get((role,quote)):return True
    return any(quote in r.get(role,"") for r in cited)
def diagnose(items,proof,evidence):
    result={"unqualified":0,"cross_clause":0,"unverified_quote":0,"verified_historical_quotes":0}
    for item in items:
        text=item["text"]; masked=list(text)
        cited=[evidence[k] for k in item.get("l4_turn_ids",[]) if k in evidence]
        for m in HISTORICAL_QUOTE.finditer(text):
            q=m["quote"]
            if not STATE.search(q):continue
            role="user" if m["actor"]=="用户" else "assistant"
            if _verified(role,q,item["sources"],proof,cited):
                # Replace just the verified quotation with a sentence boundary.
                # Preserve all outside text, including assertions following it.
                a,b=m.span("quote")
                masked[a:b]=["。"]*(b-a)
                result["verified_historical_quotes"]+=1
            else:result["unverified_quote"]+=1
        for m in STATE.finditer("".join(masked)):
            # Ambiguous cross-clause matches remain blocked, not silently waived.
            if any(x in m[0] for x in "。；！？"):result["cross_clause"]+=1
            else:result["unqualified"]+=1
    return result
def blocked(diagnostic):
    return bool(diagnostic["unqualified"] or diagnostic["cross_clause"] or diagnostic["unverified_quote"])
