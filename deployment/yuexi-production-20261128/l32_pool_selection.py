"""Optional legacy pool interventions, controlled by existing layer configuration."""
import re
VOLATILE=re.compile(r"权限|授权|工具|只读|可写|禁用|启用|不可用|失效|到期|access|authori[sz]|permission|read.only|writ(e|able)|tool|enabled|disabled",re.I)
def partition(documents, *, settings=None):
    from memory_layer_config import layer_settings
    settings=settings or layer_settings()
    if not settings.l32_document_protection:return dict(documents),{}
    held={n:t for n,t in documents.items() if VOLATILE.search(t)}
    return {n:t for n,t in documents.items() if n not in held},held

def selected(documents,names):
    eligible,_=partition(documents)
    if not isinstance(names,list) or not names or names!=sorted(eligible):
        raise ValueError("partial_pool_selection_changed")
    return eligible

def validate_output(items,rows,*,settings=None,forgotten_sources=()):
    from memory_layer_config import layer_settings
    settings=settings or layer_settings()
    known={r["id"] for r in rows}
    covered={s for i in items for s in i["sources"]}
    if type(forgotten_sources) not in (list,tuple) or any(type(s) is not str or s not in known for s in forgotten_sources) or len(set(forgotten_sources))!=len(forgotten_sources):
        raise ValueError("invalid_forgotten_sources")
    forgotten=set(forgotten_sources)
    if covered & forgotten:raise ValueError("overlapping_forgotten_sources")
    if covered | forgotten != known:raise ValueError("partial_pool_source_coverage")
    if settings.l32_keyword_filter and any(VOLATILE.search(i["text"]) for i in items):
        raise ValueError("volatile_state_in_partial_proposal")
