"""Host-owned L4 derived index. Native ReMe persistence and incremental upsert.
No model tool invokes sync. Original SQLite is always opened read-only.
"""
import asyncio,hashlib,sqlite3,time,fcntl,os
from contextlib import closing
from pathlib import Path
from l4_native_modes import date_bounds

def path_for(k):return str(k)+".md"
def source_text(r):return r["user"]+"\n"+r["assistant"]
def digest(r):
    import json
    return hashlib.sha256(json.dumps([r["id"],r["created"],r["user"],r["assistant"]],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

class L4Index:
    def __init__(self,archive_root,index_root,owner):
        self.archive=Path(archive_root).resolve()/"context.sqlite"
        self.owner=owner
        self.workspace=Path(index_root).resolve()/("l4-"+hashlib.sha256(owner.encode()).hexdigest()+"-v2")
        if self.workspace.is_relative_to(Path(archive_root).resolve()) or self.workspace==Path(archive_root).resolve():
            raise PermissionError("derived_index_must_be_separate")
        self.lock=asyncio.Lock()
        self.app=None;self.store=None;self.ready=False;self.fd=None

    def connect(self):
        db=sqlite3.connect(self.archive.as_uri()+"?mode=ro",uri=True,timeout=1)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        deadline=time.monotonic()+1.5
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
        return db

    async def start(self):
        import reme,yaml
        import l4_embedding
        from reme.application import Application
        from reme.components.file_store.base_file_store import BaseFileStore
        self.workspace.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.workspace.is_symlink() or self.workspace.stat().st_uid!=os.getuid() or self.workspace.stat().st_mode & 0o077:
            raise PermissionError("unsafe_derived_index")
        self.fd=os.open(self.workspace/".host.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            marker=self.workspace/"archive-binding"
            binding=hashlib.sha256(str(self.archive).encode()).hexdigest()
            if marker.exists():
                if marker.is_symlink() or marker.read_text()!=binding:raise PermissionError("index_archive_binding")
            else:
                if any(x.name!=".host.lock" for x in self.workspace.iterdir()):raise PermissionError("unbound_index")
                marker.write_text(binding);marker.chmod(0o600)
        except BaseException:
            os.close(self.fd);self.fd=None;raise
        c=yaml.safe_load((Path(reme.__file__).parent/'config/default.yaml').read_text())
        components={k:v for k,v in c["components"].items() if k in ("file_store","file_graph","keyword_index","tokenizer","file_chunker")}
        components["as_embedding"]={"default":{"backend":"l4_segmented_e5","dimensions":384}}
        components["embedding_store"]={"default":{"backend":"pilot_e5_store","as_embedding":"default","max_batch_size":1,"max_retries":1,"cache_version":"l4-segmented-e5-v2"}}
        components["file_store"]["default"]["embedding_store"]="default"
        self.app=Application(workspace_dir=str(self.workspace),enable_logo=False,log_to_console=False,log_to_file=False,environment={},service={"backend":"mcp","transport":"stdio","jobs":["search"],"tool_error_on_failure":True},jobs={"search":c["jobs"]["search"]},components=components)
        try:
            await self.app.start()
            self.store=self.app.context.components[BaseFileStore.component_type]["default"]
            await self.store.start()
            if not Path(self.store.component_metadata_path).resolve().is_relative_to(self.workspace.resolve()):
                raise PermissionError("unsafe_index_location")
        except BaseException:
            await self.close()
            raise

    async def sync(self,batch=32):
        """Trusted host operation: compare IDs, upsert missing completed turns only.
        Full IDs rather than max-ID watermark handle out-of-order completions.
        A restart can resume from native persisted chunks, no second database.
        """
        from reme.schema import FileNode,FileChunk
        if type(batch) is not int or not 1<=batch<=128:raise ValueError("invalid_batch")
        async with self.lock:
            self.ready=False
            with closing(self.connect()) as db:
                wanted={str(r[0]) for r in db.execute("SELECT id FROM l4_records WHERE owner=? AND assistant IS NOT NULL",(self.owner,))}
            existing=set(self.store.file_chunks)
            if existing-wanted:raise RuntimeError("unexpected_derived_ids")
            missing=sorted(wanted-existing,key=int)[:batch]
            added=0
            for i in range(0,len(missing),batch):
                keys=missing[i:i+batch]
                with closing(self.connect()) as db:
                    rows=db.execute("SELECT id,created,user,assistant FROM l4_records WHERE owner=? AND assistant IS NOT NULL AND id IN ("+",".join("?" for _ in keys)+")",[self.owner,*keys]).fetchall()
                if len(rows)!=len(keys):raise RuntimeError("archive_changed")
                await self.store.upsert([(FileNode(path=path_for(r["id"]),st_mtime=r["created"]),[FileChunk(id=str(r["id"]),path=path_for(r["id"]),text=source_text(r),metadata={"source_sha":digest(r)},start_line=1,end_line=1)]) for r in rows])
                added+=len(rows)
            if any(not self.store._embedding_dim_matches(c.embedding) for c in self.store.file_chunks.values()):
                raise RuntimeError("l4_vector_index_incomplete")
            if added:
                await self.store.dump()
                if not self.store.chunks_path.is_file() or self.store.chunks_path.stat().st_size==0:
                    raise RuntimeError("l4_index_persistence_failed")
            self.ready=set(self.store.file_chunks)==wanted
            return {"added":added,"indexed":len(self.store.file_chunks),"remaining":len(wanted-set(self.store.file_chunks))}

    async def rank(self,query,match,ceiling,start_date=None,end_date=None,limit=105,details=False,*,bounds=None):
        """Query only; never creates or updates an index."""
        from reme.steps.index.search import SearchStep
        if match not in ("fuzzy","semantic","hybrid") or not 1<=len(query.strip())<=160 or type(limit) is not int or not 1<=limit<=105:
            raise ValueError("invalid_rank")
        lo,hi=date_bounds(start_date,end_date) if bounds is None else bounds
        async with self.lock:
            if not self.ready:raise RuntimeError("l4_index_not_ready")
            with closing(self.connect()) as db:
                sql="SELECT id FROM l4_records WHERE owner=? AND assistant IS NOT NULL AND id<=?"
                args=[self.owner,ceiling]
                if lo is not None:sql+=" AND created>=?";args.append(lo)
                if hi is not None:sql+=" AND created<?";args.append(hi)
                eligible={str(r[0]) for r in db.execute(sql,args)}
            if not eligible:return []
            if not eligible<=set(self.store.file_chunks):
                raise RuntimeError("l4_index_not_ready")
            filters={"paths":[path_for(k) for k in eligible]}
            kw=await self.store.keyword_search(query,limit,filters) if match in ("fuzzy","hybrid") else []
            vec=await self.store.vector_search(query,limit,filters) if match in ("semantic","hybrid") else []
            if match!="fuzzy" and len(vec)!=min(limit,len(eligible)):raise RuntimeError("l4_vector_index_incomplete")
            hits=SearchStep._rrf_merge(vec,kw,0.7) if match=="hybrid" else vec if match=="semantic" else kw
            ids=[x.id for x in hits[:limit]]
            if not set(ids)<=eligible:raise PermissionError("l4_scope_mismatch")
            # Never return derived text; verify selected evidence against original.
            if ids:
                with closing(self.connect()) as db:
                    rows={str(r["id"]):r for r in db.execute("SELECT id,created,user,assistant FROM l4_records WHERE owner=? AND assistant IS NOT NULL AND id IN ("+",".join("?" for _ in ids)+")",[self.owner,*ids])}
                for k in ids:
                    if k not in rows or self.store.file_chunks[k].metadata.get("source_sha")!=digest(rows[k]):
                        raise RuntimeError("l4_source_mismatch")
            return [(int(x.id),float(x.score)) for x in hits[:limit]] if details else ids

    async def close(self):
        self.ready=False
        try:
            if self.app is not None:await self.app.close()
        finally:
            self.app=None;self.store=None
            if self.fd is not None:os.close(self.fd);self.fd=None
