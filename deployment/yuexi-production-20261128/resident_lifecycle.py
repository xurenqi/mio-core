"""Opt-in trusted-host lifecycle, single synthetic owner; never an authorization source."""
import asyncio,os,sys,threading,time
from pathlib import Path
from bridge import ResidentBridge
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
_lock=threading.RLock();_current=None
class Lifecycle:
 def __init__(self,root):
  self.root=Path(root).resolve();self.ready=threading.Event();self.closed=threading.Event();self.loop=None;self.stop=None;self.bridge=None;self.error=None;self.thread=threading.Thread(target=self._run,daemon=True)
 def _run(self):
  try:asyncio.run(self._main())
  except BaseException as e:self.error=type(e).__name__
  finally:self.ready.set();self.closed.set()
 async def _main(self):
  self.loop=asyncio.get_running_loop();self.stop=asyncio.Event();base=Path(__file__).resolve().parent;env={'PATH':'/usr/bin:/bin','HOME':str(self.root),'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'}
  async with stdio_client(StdioServerParameters(command=sys.executable,args=[str(base/'search_server.py')],cwd=str(self.root),env=env)) as (r,w):
   async with ClientSession(r,w) as s:
    await s.initialize();assert [x.name for x in (await s.list_tools()).tools]==['search'];self.bridge=ResidentBridge(self.root,s,self.loop,sys.executable,base);self.ready.set();await self.stop.wait()
 def start(self):
  self.thread.start()
  if not self.ready.wait(15) or self.bridge is None or self.error:self.close();raise RuntimeError('resident_start_failed')
 def close(self):
  if self.bridge:self.bridge.poisoned=True
  if self.loop and self.stop and not self.closed.is_set():self.loop.call_soon_threadsafe(self.stop.set)
  if self.thread.is_alive():self.thread.join(15)
  if self.thread.is_alive():raise RuntimeError('resident_close_unconfirmed')
def install_for_synthetic_host(root):
 """Only a separately approved host may choose an isolated synthetic root. No automatic index prewarm/read."""
 global _current
 with _lock:
  if _current is not None:raise RuntimeError('resident_already_installed')
  p=Path(root).resolve();l=Lifecycle(p);l.start();_current=l;return l
def active_bridge():
 with _lock:return _current.bridge if _current is not None else None
def shutdown():
 global _current
 with _lock:
  l=_current
  if l is not None:l.close();_current=None
