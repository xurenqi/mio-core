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


def row_document_map(documents,rows):
    """Bind the current task-local IDs to their exact input documents."""
    from l4_preview_recency import entries
    row_docs={}
    original_lines={}
    cursor=0
    for name,text in documents.items():
        parsed=entries(text)
        for entry in parsed or [None]:
            if cursor>=len(rows) or rows[cursor]["id"]!="s"+str(cursor+1):
                raise ValueError("pool_row_mapping_changed")
            sid=rows[cursor]["id"]
            row_docs[sid]=name
            if entry is not None:
                original_lines[sid]=entry[2]
            cursor+=1
    if cursor!=len(rows):
        raise ValueError("pool_row_mapping_changed")
    return row_docs,original_lines


def addressed_pool(documents,rows,items,forgotten_sources):
    """Select touched files; carry omitted compacted lines verbatim into the anchor."""
    from l4_preview_recency import entries
    row_docs,original_lines=row_document_map(documents,rows)
    covered={s for i in items for s in i["sources"]}
    addressed=covered|set(forgotten_sources)
    if not addressed<=set(row_docs):
        raise ValueError("invalid_recency_sources")
    touched={row_docs[sid] for sid in addressed}
    chosen={n:t for n,t in documents.items() if n in touched}
    retained=[line for sid,line in original_lines.items()
              if row_docs[sid] in touched and sid not in addressed]
    # A raw/legacy record is a single logical source; an omitted one cannot
    # be in a touched file. Never silently discard an unmappable record.
    if any(name in touched and sid not in addressed and sid not in original_lines
           for sid,name in row_docs.items()):
        raise ValueError("pool_row_mapping_changed")
    # Existing guarded pool contract requires a nonempty updated anchor.
    # For forget-only, reuse an untouched compacted file if necessary.
    if chosen and not items and not retained and len(chosen)<18:
        for name,text in documents.items():
            if name not in chosen and entries(text):
                chosen[name]=text
                retained=[line for sid,line in original_lines.items() if row_docs[sid]==name]
                break
    if not chosen or (not items and not retained):
        return {},[],len(documents),[],[]
    return chosen,items,len(documents)-len(chosen),list(forgotten_sources),retained
