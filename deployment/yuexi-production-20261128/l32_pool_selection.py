"""Conservative partial pool: volatile state documents remain byte-for-byte intact."""
import re
VOLATILE=re.compile(r"权限|授权|工具|只读|可写|禁用|启用|不可用|失效|到期|access|authori[sz]|permission|read.only|writ(e|able)|tool|enabled|disabled",re.I)
def partition(documents):
    held={n:t for n,t in documents.items() if VOLATILE.search(t)}
    return {n:t for n,t in documents.items() if n not in held},held

def selected(documents,names):
    eligible,_=partition(documents)
    if not isinstance(names,list) or not names or names!=sorted(eligible):
        raise ValueError("partial_pool_selection_changed")
    return eligible

def validate_output(items,rows):
    known={r["id"] for r in rows}
    covered={s for i in items for s in i["sources"]}
    if covered!=known:raise ValueError("partial_pool_source_coverage")
    if any(VOLATILE.search(i["text"]) for i in items):
        raise ValueError("volatile_state_in_partial_proposal")
