"""One model request only. Existing core API supplies its own credentials."""
import json
from reme_schema import TOOLS,READ,bounded


def plan(send,model,payload):
    data=json.loads(payload)
    if set(data)!= {'messages','scope'} or data['scope'] not in ('read','write') or not isinstance(data['messages'],list):
        raise ValueError('invalid planning payload')
    bounded(data)
    request={'model':model,'messages':data['messages'],
        'tools':[t for t in TOOLS if data['scope']=='write' or t['function']['name'] in READ],
        'tool_choice':'auto','parallel_tool_calls':False,'max_tokens':384,
        'thinking':{'type':'disabled'}}
    result=send(request);choice=result['choices'][0]
    return {'message':choice['message'],'finish_reason':choice['finish_reason']}
