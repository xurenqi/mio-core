"""Strict bounded object parsing; no repair of model-generated content."""
import json,re
def _pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError("l4_json_duplicate_field")
        out[k]=v
    return out
def _constant(_):
    raise ValueError("l4_json_nonfinite")
def parse(value):
    if type(value) is not str:raise ValueError("l4_json_wrong_type")
    if len(value.encode())>16000:raise ValueError("l4_json_over_budget")
    s=value.strip()
    if not s:raise ValueError("l4_json_empty")
    # Accept exactly one complete Markdown fence; never extract from surrounding prose.
    if s.startswith("```"):
        match=re.fullmatch(r"```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```",s,re.I)
        if not match:raise ValueError("l4_json_invalid_fence")
        s=match.group(1).strip()
    if not s.startswith("{"):raise ValueError("l4_json_not_object")
    try:
        result=json.loads(s,object_pairs_hook=_pairs,parse_constant=_constant)
    except json.JSONDecodeError as exc:
        if exc.msg=="Extra data":code="l4_json_trailing_data"
        elif exc.pos>=max(0,len(s)-1) or exc.msg.startswith("Unterminated string"):code="l4_json_incomplete"
        else:code="l4_json_invalid_syntax"
        error=ValueError(code)
        # Structural diagnostics only: never retain rejected memory text.
        error.format_diagnostic={"stage":"json_syntax","message":exc.msg,
            "position":exc.pos,"line":exc.lineno,"column":exc.colno,
            "characters":len(s),"nearby_structure":"".join(
                c if c in '{}[],:"\\ \n\r\t' else '?' for c in s[max(0,exc.pos-24):exc.pos+24])}
        raise error from exc
    if not isinstance(result,dict):raise ValueError("l4_json_not_object")
    return result
ERROR_CODES=frozenset({"l4_json_duplicate_field","l4_json_nonfinite","l4_json_wrong_type","l4_json_over_budget","l4_json_empty","l4_json_invalid_fence","l4_json_not_object","l4_json_trailing_data","l4_json_incomplete","l4_json_invalid_syntax"})
