"""One model request only. Existing core API supplies its own credentials."""
import json
from reme_schema import TOOLS,READ,bounded


def plan(send,model,payload,*,deepseek=True):
    data=json.loads(payload)
    purpose=data.pop('deepseek_purpose',None)
    if purpose not in (None,'chat','idle'):
        raise ValueError('invalid DeepSeek purpose')
    if set(data) not in ({'messages','scope'},{'messages','scope','mcp_tools'},{'messages','scope','mcp_tools','tools_disabled'}) or data['scope'] not in ('read','write') or not isinstance(data['messages'],list):
        raise ValueError('invalid planning payload')
    bounded(data)
    request={'model':model,'messages':data['messages'],
        'tools':[t for t in TOOLS if data['scope']=='write' or t['function']['name'] in READ],
        'tool_choice':'auto','parallel_tool_calls':False,'max_tokens':768,
        'thinking':{'type':'disabled'}}
    chat=bool(data['messages'] and data['messages'][0].get('content','').startswith(('[CHAT_READONLY_V1]','[CHAT_MEMORY_V1]')))
    if purpose=='chat' and not chat:
        raise ValueError('invalid chat purpose')
    if purpose=='idle' and (chat or data['scope']!='read' or data.get('mcp_tools')!=[]):
        raise ValueError('invalid idle purpose')
    if deepseek and purpose=='chat':
        request['temperature']=0.85
    elif deepseek and purpose=='idle':
        request['thinking']={'type':'enabled'}
        request['reasoning_effort']='high'
        request.pop('temperature',None)
    if 'tools_disabled' in data and (not chat or data['tools_disabled'] is not True):raise ValueError('invalid final answer mode')
    if chat:
        request['tools']=[t for t in request['tools'] if data['scope']=='write' or t['function']['name'] in ('search','memory_fetch','memory_history')]
        if data.get('tools_disabled'):request['tool_choice']='none'
        request['parallel_tool_calls']=not data.get('tools_disabled',False)
        request['max_tokens']=1024 if data['scope']=='write' else 512
    if 'mcp_tools' in data and request.get('tools'):
        from mcp_planning import discovered_schemas
        tools = discovered_schemas(data, TOOLS, READ)
        if chat:tools=sorted(tools,key=lambda item:item['function']['name'])
        request['tools'] = tools
        if not tools:
            request.pop('tool_choice',None)
            request.pop('parallel_tool_calls',None)
    if any(tool["function"]["name"] == "mcp__yuexi__propose_cognition"
           for tool in request.get("tools", [])):
        request["max_tokens"] = max(request["max_tokens"], 1200)
    if chat:
        # Present only the catalog that the existing authorization and scope
        # filters actually offered. Do not alter schemas, choices or permissions.
        tools = request.get("tools", [])
        functions = sorted((t["function"] for t in tools), key=lambda f: f["name"])
        lines = []
        for f in functions:
            description = " ".join((f.get("description") or "").split())
            lines.append(f["name"] + ("：" + description[:64] if description else ""))
        header = "\n\n本轮工具简表（程序生成；实际可调用性以当前工具选择、权限及预算为准）："
        for entries in (lines, [f["name"] for f in functions]):
            note = header + ("\n" + "\n".join(entries) if entries else "无")
            messages = [dict(m) for m in data["messages"]]
            messages[0]["content"] += note
            try:
                bounded({**data, "messages": messages})
            except ValueError:
                continue
            request["messages"] = messages
            break
    if chat:
        from cognition_context import strip_history_markers
        messages = [dict(message) for message in request["messages"]]
        l4_calls = set()
        for message in messages:
            role = message["role"]
            if role == "assistant":
                l4_calls.update(call["id"] for call in (message.get("tool_calls") or ())
                                if call["function"]["name"] == "mcp__yuexi__search_l4")
            content = message.get("content")
            if not isinstance(content, str):
                continue
            if role == "system" and "\n<L0>\n" in content:
                # Outstanding tasks may still carry pre-deployment wrappers.
                for tag in ("L0", "L1"):
                    content = content.replace(f"<{tag}>\n", "", 1).replace(f"\n</{tag}>", "", 1)
                message["content"] = content
            elif (role == "assistant" or
                  (role == "user" and content.startswith("L3.2 历史记忆（")) or
                  (role == "tool" and message.get("tool_call_id") in l4_calls)):
                message["content"] = strip_history_markers(content)
        request["messages"] = messages
    from time import monotonic
    from model_usage import sample
    started=monotonic()
    result=send(request);choice=result['choices'][0]
    meter=sample('reasoning',result.get('usage'),round((monotonic()-started)*1000),model)
    message=choice['message']
    if deepseek and purpose=='idle':
        message={key:value for key,value in message.items() if key!='reasoning_content'}
    return {'message':message,'finish_reason':choice['finish_reason'],'model_usage':meter}
