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
    if not isinstance(names,list) or not names or any(type(n) is not str for n in names) or names!=sorted(set(names)) or not set(names)<=set(eligible):
        raise ValueError("partial_pool_selection_changed")
    return {n:eligible[n] for n in names}

def validate_output(items,rows,*,settings=None,forgotten_sources=(),allow_partial=False):
    from memory_layer_config import layer_settings
    settings=settings or layer_settings()
    known={r["id"] for r in rows}
    covered={s for i in items for s in i["sources"]}
    if type(forgotten_sources) not in (list,tuple) or any(type(s) is not str or s not in known for s in forgotten_sources) or len(set(forgotten_sources))!=len(forgotten_sources):
        raise ValueError("invalid_forgotten_sources")
    forgotten=set(forgotten_sources)
    if covered & forgotten:raise ValueError("overlapping_forgotten_sources")
    if not covered<=known:raise ValueError("invalid_recency_sources")
    if not allow_partial and covered | forgotten != known:raise ValueError("partial_pool_source_coverage")
    if settings.l32_keyword_filter and any(VOLATILE.search(i["text"]) for i in items):
        raise ValueError("volatile_state_in_partial_proposal")


def addressed_pool(documents,rows,items,forgotten_sources):
    """Preserve entire files for omitted rows, and close over cross-file merges."""
    from l4_preview_recency import entries
    row_docs={}
    cursor=0
    for name,text in documents.items():
        for _ in range(len(entries(text) or [None])):
            if cursor>=len(rows) or rows[cursor]["id"]!="s"+str(cursor+1):
                raise ValueError("pool_row_mapping_changed")
            row_docs[rows[cursor]["id"]]=name
            cursor+=1
    if cursor!=len(rows):
        raise ValueError("pool_row_mapping_changed")
    covered={s for i in items for s in i["sources"]}
    addressed=covered|set(forgotten_sources)
    if not addressed<=set(row_docs):
        raise ValueError("invalid_recency_sources")
    held={name for sid,name in row_docs.items() if sid not in addressed}
    groups=[{row_docs[s] for s in i["sources"]} for i in items]
    while True:
        expanded=held|set().union(*(g for g in groups if g&held))
        if expanded==held:break
        held=expanded
    chosen={n:t for n,t in documents.items() if n not in held}
    selected_items=[i for i,g in zip(items,groups) if g<=set(chosen)]
    # A forget-only plan has no anchor content; leave those files unchanged.
    if not chosen or not selected_items:
        return {},[],len(documents),[]
    return chosen,selected_items,len(held),[s for s in forgotten_sources if row_docs[s] in chosen]
