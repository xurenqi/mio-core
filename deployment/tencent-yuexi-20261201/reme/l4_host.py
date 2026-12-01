"""Fixed-owner resident index; trusted host refresh, single private MCP tool."""
import asyncio,threading,time,json,sys
from pathlib import Path
from datetime import timedelta
from mcp.shared.memory import create_connected_server_and_client_session
from l4_index import L4Index
from l4_read_mcp import make_server

class Host:
    def __init__(self,archive_root,index_root,owner):
        self.owner=owner
        self.index=L4Index(archive_root,index_root,owner)
        self.loop=None;self.wake=None;self.stop=None;self.error=None;self.catalog=None
        self.ready=threading.Event();self.closed=threading.Event()
        self.thread=threading.Thread(target=self._run,daemon=True,name="l4-index-host")
    def _run(self):
        try:asyncio.run(self._main())
        except BaseException as e:self.error=type(e).__name__
        finally:self.ready.set();self.closed.set()
    async def _main(self):
        self.loop=asyncio.get_running_loop();self.wake=asyncio.Event();self.stop=asyncio.Event()
        try:
            await self.index.start()
            async with create_connected_server_and_client_session(make_server(self.owner,None,self.index)) as s:
                catalog=(await s.list_tools()).tools
                if [x.name for x in catalog]!=["search_l4"]:raise PermissionError("invalid_l4_catalog")
                tool=catalog[0]
                self.catalog={"type":"function","function":{"name":tool.name,"description":tool.description,"parameters":tool.inputSchema}}
            while not self.stop.is_set():
                self.wake.clear()
                try:
                    result=await self.index.sync(batch=16)
                    if result["added"] or not self.ready.is_set():
                        print("L4_INDEX_SYNC",result["indexed"],result["remaining"],file=sys.stderr,flush=True)
                    if not result["remaining"]:
                        self.error=None;self.ready.set()
                    else:
                        await asyncio.sleep(.05);continue
                except Exception as e:
                    self.error=type(e).__name__;self.ready.set()
                    # Never log text, paths from exceptions, or archive contents.
                    code=str(e) if str(e) in {"l4_vector_index_incomplete","l4_index_persistence_failed","unexpected_derived_ids","archive_changed"} else type(e).__name__
                    print("L4_INDEX_SYNC_ERROR",code,file=sys.stderr,flush=True)
                try:await asyncio.wait_for(self.wake.wait(),timeout=15)
                except TimeoutError:pass
        finally:await self.index.close()
    def start(self):
        self.thread.start()
    def notify(self,owner):
        if owner==self.owner and self.loop and self.wake and not self.closed.is_set():
            self.loop.call_soon_threadsafe(self.wake.set)
    def discover(self,owner):
        if owner!=self.owner or self.catalog is None or self.closed.is_set():raise PermissionError("l4_catalog_unavailable")
        return self.catalog
    async def _search(self,req,ceiling,history):
        async with create_connected_server_and_client_session(make_server(self.owner,ceiling,self.index,history),read_timeout_seconds=timedelta(seconds=3)) as s:
            r=await s.call_tool("search_l4",req)
            if r.isError:raise RuntimeError("l4_mcp_failed")
            d=r.structuredContent or json.loads(r.content[0].text)
            return d.get("result",d)
    def search(self,owner,req,ceiling,expires,history=()):
        if owner!=self.owner or self.closed.is_set() or not self.ready.is_set() or self.error or not self.loop:
            raise PermissionError("l4_host_unavailable")
        left=expires-time.time()
        if not 0<left<=5:raise TimeoutError("l4_lease_expired")
        f=asyncio.run_coroutine_threadsafe(self._search(req,ceiling,history),self.loop)
        try:
            result=f.result(timeout=left)
            if time.time()>=expires:raise TimeoutError("l4_result_expired")
            return result
        except BaseException:f.cancel();raise
    def close(self):
        if self.loop and self.stop and self.wake and not self.closed.is_set():
            self.loop.call_soon_threadsafe(self.stop.set);self.loop.call_soon_threadsafe(self.wake.set)
        self.thread.join(15)
        if self.thread.is_alive():raise RuntimeError("l4_host_close_unconfirmed")

_host=None
def start(owner,archive_root,index_root):
    global _host
    if _host is not None:raise RuntimeError("l4_host_already_started")
    # Run the existing trusted schema initializer before opening the read-only index.
    import context_store
    from contextlib import closing
    if Path(archive_root).resolve()!=context_store.ROOT.resolve():
        raise PermissionError("l4_archive_root_mismatch")
    with closing(context_store.connect()):
        pass
    _host=Host(archive_root,index_root,owner);_host.start()
    return _host
def require():
    if _host is None:raise RuntimeError("l4_host_unavailable")
    return _host
def notify(owner):
    if _host is not None:_host.notify(owner)
def close():
    global _host
    if _host is not None:_host.close();_host=None
