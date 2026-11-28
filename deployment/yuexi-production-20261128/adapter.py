import sys,asyncio,time,resource
from pathlib import Path
from reme.components import R
from reme.components.as_embedding import BaseAsEmbedding
from reme.components.embedding_store.local_embedding_store import LocalEmbeddingStore
sys.path.insert(0,'/home/ubuntu/memory-core-v2-dev-20261126/src')
sys.path.append('/home/ubuntu/yuexi-embedding-pilot.tCM0C7/venv/lib/python3.12/site-packages')
from memory_core.e5_v2 import E5Embedder
@R.register('pilot_e5')
class PilotE5(BaseAsEmbedding):
 async def _start(self):
  p=Path('/home/ubuntu/yuexi-embedding-pilot.tCM0C7'); t=time.perf_counter(); self.engine=E5Embedder(p/'model.onnx',p/'tokenizer.json'); self.lock=asyncio.Lock(); print('E5_INIT_MS',round((time.perf_counter()-t)*1000,2),file=sys.stderr,flush=True)
 async def __call__(self,inputs,**kwargs):
  async with self.lock:
   out=[]
   for s in inputs:
    mode,sep,text=s.partition(': ')
    if not sep or mode not in ('query','passage'): mode,text='query',s
    start=time.perf_counter(); out.extend(self.engine.embed([text],query=mode=='query')); print('E5_REAL',mode,round((time.perf_counter()-start)*1000,2),'rss_mib',round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),file=sys.stderr,flush=True)
   return out
@R.register('pilot_e5_store')
class E5Store(LocalEmbeddingStore):
 def _truncate(self,text): return text
 async def get_embedding(self,input_text,**kwargs):
  v=await super().get_embeddings(['query: '+input_text],**kwargs); return v[0] if v else None
 async def get_embeddings(self,input_text,**kwargs):
  return await super().get_embeddings(['passage: '+s for s in input_text],**kwargs)
