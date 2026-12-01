"""Reuse ReMe file store, existing local E5 and RRF; disposable isolated index prototype."""
from datetime import date,datetime,time,timedelta,timezone
from pathlib import Path
import tempfile,sys
from contextlib import redirect_stdout

def date_bounds(start,end,*,zone=timezone.utc):
    def parse(v):
        if v is None:return None
        d=date.fromisoformat(v)
        if d.isoformat()!=v:raise ValueError("invalid_date")
        return datetime.combine(d,time.min,zone)
    a,b=parse(start),parse(end)
    if a is not None and b is not None and a>b:raise ValueError("invalid_date_range")
    return a.timestamp() if a else None,(b+timedelta(days=1)).timestamp() if b else None

async def rank_rows(rows,query,match):
    if match in ("date","exact"):return sorted(rows,key=int,reverse=True)
    with tempfile.TemporaryDirectory(prefix="l4-derived-") as t,redirect_stdout(sys.stderr):
        import reme,yaml
        from reme.application import Application
        from reme.components.file_store.base_file_store import BaseFileStore
        from reme.schema import FileNode,FileChunk
        from reme.steps.index.search import SearchStep
        c=yaml.safe_load((Path(reme.__file__).parent/'config/default.yaml').read_text())
        components={k:v for k,v in c["components"].items() if k in ("file_store","file_graph","keyword_index","tokenizer","file_chunker")}
        vector=match in ("semantic","hybrid")
        if vector:
            import adapter
            components["as_embedding"]={"default":{"backend":"pilot_e5","dimensions":384}}
            components["embedding_store"]={"default":{"backend":"pilot_e5_store","as_embedding":"default","max_batch_size":1,"max_retries":1,"cache_version":"e5-semantic-benchmark-v1"}}
        components["file_store"]["default"]["embedding_store"]="default" if vector else ""
        app=Application(workspace_dir=t,enable_logo=False,log_to_console=False,log_to_file=False,environment={},service={"backend":"mcp","transport":"stdio","jobs":["search"],"tool_error_on_failure":True},jobs={"search":c["jobs"]["search"]},components=components)
        await app.start()
        try:
            store=app.context.components[BaseFileStore.component_type]["default"]
            await store.start()
            if not Path(store.component_metadata_path).resolve().is_relative_to(Path(t).resolve()):
                raise PermissionError("unsafe_derived_index_location")
            await store.upsert([(FileNode(path=k+".md",st_mtime=r["created"]),[FileChunk(id=k,path=k+".md",text=r["user"]+"\n"+r["assistant"],start_line=1,end_line=1)]) for k,r in rows.items()])
            keyword=await store.keyword_search(query,len(rows),{}) if match in ("fuzzy","hybrid") else []
            semantic=await store.vector_search(query,len(rows),{}) if vector else []
            if vector and len(semantic)!=len(rows):raise RuntimeError("l4_vector_index_incomplete")
            ranked=SearchStep._rrf_merge(semantic,keyword,0.7) if match=="hybrid" else semantic if vector else keyword
            return [x.id for x in ranked]
        finally:
            await app.close()
