"""Private STDIO ReMe client. User data enters stdin, never shell execution."""
import asyncio,json,os,sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    data=json.load(sys.stdin)
    from reme_schema import FIELDS
    if set(data)!= {'name','args'} or data['name'] not in FIELDS:raise ValueError('invalid tool')
    env={k:os.environ[k] for k in ('PATH','HOME','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','REME_PERMIT_UNTIL','REME_TASK_SCOPE') if k in os.environ}
    server=os.path.join(os.path.dirname(__file__),'reme_mcp_server.py')
    async with stdio_client(StdioServerParameters(command=sys.executable,args=[server],cwd=os.getcwd(),env=env)) as (r,w):
        async with ClientSession(r,w) as session:
            await session.initialize();await asyncio.sleep(.2)
            result=await session.call_tool(data['name'],data['args'])
            answer=' '.join(p.text for p in result.content if p.type=='text')
            if len(answer.encode())>6000:raise ValueError('tool result budget')
            print(json.dumps({'isError':result.isError,'answer':answer},ensure_ascii=False),flush=True)

if __name__=='__main__':asyncio.run(main())
