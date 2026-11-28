'''L4-only bounded local E5 segmentation. No modification of original archive or normal search.'''
import math
from reme.components import R
from adapter import PilotE5
def pieces(text,engine,query):
    prefix='query: ' if query else 'passage: '
    # Split by actual token budget; retain every non-whitespace character.
    stack=[text]
    while stack:
        value=stack.pop()
        if not value.strip():continue
        if len(value)<=12000:
            n=len(engine.tok.encode(prefix+value).ids)
            if n<=256:
                yield value,n
                continue
        if len(value)<=1:raise ValueError('l4_embedding_segment_invalid')
        mid=len(value)//2
        stack.extend((value[mid:],value[:mid]))
@R.register('l4_segmented_e5')
class L4SegmentedE5(PilotE5):
    async def __call__(self,inputs,**kwargs):
        import numpy as np
        import asyncio
        async with self.lock:
            result=[]
            for raw in inputs:
                mode,sep,text=raw.partition(': ')
                if not sep or mode not in ('query','passage'):mode,text='query',raw
                query=mode=='query'
                vec=np.zeros(384,dtype=np.float64);weight=0
                for part,n in pieces(text,self.engine,query):
                    # The ONNX engine is synchronous; release the event loop between pieces.
                    v=np.asarray(await asyncio.to_thread(self.engine.embed,[part],query=query),dtype=np.float64)
                    if v.shape!=(1,384) or not np.all(np.isfinite(v)):raise ValueError('l4_embedding_invalid_vector')
                    vec+=v[0]*n;weight+=n
                norm=np.linalg.norm(vec)
                if not weight or not math.isfinite(norm) or norm<=0:raise ValueError('l4_embedding_empty')
                result.append((vec/norm).tolist())
            return result
