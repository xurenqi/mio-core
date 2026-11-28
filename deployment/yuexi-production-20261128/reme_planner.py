"""One model request only. Existing core API supplies its own credentials."""
import json
from reme_schema import TOOLS,READ,bounded


def plan(send,model,payload):
    data=json.loads(payload)
    if set(data) not in ({'messages','scope'},{'messages','scope','mcp_tools'}) or data['scope'] not in ('read','write') or not isinstance(data['messages'],list):
        raise ValueError('invalid planning payload')
    bounded(data)
    request={'model':model,'messages':data['messages'],
        'tools':[t for t in TOOLS if data['scope']=='write' or t['function']['name'] in READ],
        'tool_choice':'auto','parallel_tool_calls':False,'max_tokens':768,
        'thinking':{'type':'disabled'}}
    chat=bool(data['messages'] and data['messages'][0].get('content','').startswith(('[CHAT_READONLY_V1]','[CHAT_MEMORY_V1]')))
    if chat:
        request['tools']=[t for t in request['tools'] if data['scope']=='write' or t['function']['name'] in ('search','memory_fetch','memory_history')]
        if sum(m.get('role')=='tool' for m in data['messages'])>=(4 if data['scope']=='write' else 2):request['tool_choice']='none'
        request['max_tokens']=1024 if data['scope']=='write' else 512
    if 'mcp_tools' in data and request.get('tools'):
        from mcp_planning import discovered_schemas
        tools = discovered_schemas(data, TOOLS, READ)
        request['tools'] = tools
        if not tools:
            request.pop('tool_choice',None)
            request.pop('parallel_tool_calls',None)
    if any(tool["function"]["name"] == "mcp__yuexi__propose_cognition"
           for tool in request.get("tools", [])):
        request["max_tokens"] = max(request["max_tokens"], 1200)
    from time import monotonic
    from model_usage import sample
    started=monotonic()
    result=send(request);choice=result['choices'][0]
    meter=sample('reasoning',result.get('usage'),round((monotonic()-started)*1000),model)
    return {'message':choice['message'],'finish_reason':choice['finish_reason'],'model_usage':meter}
