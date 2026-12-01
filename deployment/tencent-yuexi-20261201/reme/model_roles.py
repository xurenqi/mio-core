"""Translate existing planner messages using AgentScope's native model adapters."""

import asyncio
import json
from time import monotonic
from collections.abc import Mapping
from urllib.parse import urlsplit

import httpx

from agentscope.credential import DeepSeekCredential, OpenAICredential
from agentscope.message import AssistantMsg, SystemMsg, ToolCallBlock, ToolResultBlock, UserMsg
from agentscope.model import DeepSeekChatModel, OpenAIChatModel

from model_role_config import credential, roles

ADAPTERS = {"openai_chat": (OpenAIChatModel, OpenAICredential),
            "deepseek_chat": (DeepSeekChatModel, DeepSeekCredential)}


def available(role):
    return role in roles()


def messages_for_adapter(messages):
    result = []
    names = {}
    for entry in messages:
        role = entry["role"]
        content = entry.get("content") or ""
        if role == "system":
            result.append(SystemMsg("system", content))
        elif role == "user":
            result.append(UserMsg("user", content))
        elif role == "assistant":
            blocks = [{"type": "text", "text": content}] if content else []
            for call in entry.get("tool_calls", []):
                name = call["function"]["name"]
                names[call["id"]] = name
                blocks.append(ToolCallBlock(id=call["id"], name=name, input=call["function"]["arguments"]))
            result.append(AssistantMsg("assistant", blocks))
        elif role == "tool":
            identifier = entry["tool_call_id"]
            block = ToolResultBlock(id=identifier, name=names[identifier], output=content)
            if not result or result[-1].role != "assistant":
                raise ValueError("orphan planner tool result")
            result[-1].content.append(block)
        else:
            raise ValueError("unknown planner message role")
    return result


async def native_request(config, request, *, transport=None, timeout=8.0):
    started = monotonic()
    factory, credential_type = ADAPTERS[config["protocol"]]
    kwargs = {"max_tokens": request["max_tokens"]}
    if request.get("response_format"):
        kwargs["response_format"] = request["response_format"]
    if request.get("temperature") is not None:
        kwargs["temperature"] = request["temperature"]
    if request.get("tools"):
        kwargs["parallel_tool_calls"] = request.get("parallel_tool_calls", False)
        if config["protocol"] == "deepseek_chat" and request.get("tool_choice") in ("auto", "none"):
            from agentscope.tool import ToolChoice
            kwargs["tool_choice"] = ToolChoice(mode=request["tool_choice"])
    deepseek_params = {}
    if config["protocol"] == "deepseek_chat" and request.get("reasoning_effort") == "high":
        deepseek_params["parameters"] = DeepSeekChatModel.Parameters(
            thinking_enable=True, reasoning_effort="high", temperature=None)
    model_name = config["model"].lower()
    if (
        request.get("thinking") is False
        and (request.get("response_format") == {"type": "json_object"} or request.get("tools"))
        and config["protocol"] == "openai_chat"
        and urlsplit(config["base_url"]).hostname == "dashscope.aliyuncs.com"
        and model_name.startswith("qwen") and "thinking" not in model_name
    ):
        kwargs["extra_body"] = {"enable_thinking": False}
    wire_finish = []
    wire_usage = []

    async def verify_finish(response):
        if response.is_success:
            raw = await response.aread()
            if len(raw) > 128000:
                raise ValueError("model response exceeds wire budget")
            body = json.loads(raw)
            choices = body.get("choices")
            if config["protocol"] in ("deepseek_chat", "openai_chat") and isinstance(body.get("usage"), dict):
                wire_usage.append(body["usage"])
            if not isinstance(choices, list) or len(choices) != 1:
                raise ValueError("model response must contain one choice")
            wire_finish.append(choices[0].get("finish_reason"))

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, transport=transport,
                                 event_hooks={"response": [verify_finish]}) as client:
        model = factory(
            model=config["model"], credential=credential_type(api_key=credential(config), base_url=config["base_url"]),
            **deepseek_params, stream=False, max_retries=0, client_kwargs={"timeout": timeout,
                           "max_retries": 0, "http_client": client},
        )
        result = await asyncio.wait_for(model(
            messages_for_adapter(request["messages"]), tools=request.get("tools"), **kwargs
        ), timeout=timeout)
    text, calls = [], []
    for block in result.content:
        if block.type == "text":
            text.append(block.text)
        elif block.type == "tool_call":
            calls.append({"id": block.id, "type": "function",
                          "function": {"name": block.name, "arguments": block.input}})
    reason = getattr(result.finished_reason, "value", result.finished_reason)
    finish = "interrupted"
    expected = "tool_calls" if calls else "stop"
    if reason == "completed" and wire_finish == [expected]:
        finish = expected
    message = {"role": "assistant", "content": "".join(text), "tool_calls": calls}
    if len(json.dumps(message, ensure_ascii=False).encode()) > 16000:
        raise ValueError("model response exceeds existing limit")
    usage = None
    if result.usage:
        usage = dict(result.usage) if isinstance(result.usage, Mapping) else result.usage.model_dump(mode="json")
    if len(wire_usage) == 1:
        usage = {**(usage or {}), **wire_usage[0]}
    return {"choices": [{"finish_reason": finish, "message": message}],
            "usage": usage, "elapsed_ms": round((monotonic() - started) * 1000)}


def response_for(role, request, *, profile=None, l4_owner=None):
    profile = profile or roles().get(role)
    if profile is None:
        raise RuntimeError("model role not configured")
    if request.get("tools") and "tools" not in profile["capabilities"]:
        raise PermissionError("tool capability disabled")
    if role == "compression" and request.get("tools"):
        from l4_host import require
        if not l4_owner or request["tools"] != [require().discover(l4_owner)]:
            raise PermissionError("compression_l4_tool_only")
    if request.get("response_format") and "json" not in profile["capabilities"]:
        raise PermissionError("JSON capability disabled")
    timeout = 18.0 if role in ("review", "compression") else (16.0 if request.get("parallel_tool_calls") else 8.0)
    return asyncio.run(native_request(profile, request, timeout=timeout))


def plan(payload):
    from reme_planner import plan as existing_plan

    profile = roles().get("reasoning")
    if profile is None:
        return None
    return existing_plan(lambda request: response_for("reasoning", request, profile=profile),
                         profile["model"], payload, deepseek=profile["protocol"]=="deepseek_chat")


def structured(role, messages, *, max_tokens, thinking=None):
    from model_usage import record, sample
    started = monotonic()
    profile = roles().get(role)
    result = response_for(role, {
        "messages": messages, "max_tokens": max_tokens, "temperature": 0.1, "thinking": thinking,
        "response_format": {"type": "json_object"},
    })
    record(sample(role, result.get("usage"), round((monotonic() - started) * 1000),
                  profile.get("model") if profile else None))
    choice = result["choices"][0]
    if choice["finish_reason"] != "stop" or choice["message"]["tool_calls"]:
        raise ValueError("invalid structured model response")
    return json.loads(choice["message"]["content"])

def compression_l4(owner,messages,offer):
    """One planner model request, never executes a tool. The signed queue does that."""
    from model_usage import record,sample
    from l4_host import require
    from jsonschema import Draft202012Validator
    import re
    start=monotonic()
    profile=roles().get("compression")
    request={"messages":messages,"max_tokens":1800,"thinking":False}
    if offer:
        schema=require().discover(owner)
        if schema["function"]["name"]!="search_l4":raise PermissionError("invalid_l4_catalog")
        request["tools"]=[schema]
    request["response_format"]={"type":"json_object"}
    result=response_for("compression",request,profile=profile,l4_owner=owner)
    record(sample("compression",result.get("usage"),round((monotonic()-start)*1000),profile.get("model") if profile else None))
    choice=result["choices"][0];message=choice["message"];calls=message.get("tool_calls") or []
    if choice["finish_reason"]=="tool_calls":
        if not offer or len(calls)!=1:raise ValueError("invalid_l4_native_call")
        call=calls[0];fn=call["function"];cid=call["id"]
        if fn["name"]!="search_l4" or not isinstance(cid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",cid):
            raise ValueError("invalid_l4_native_call")
        args=fn["arguments"]
        if isinstance(args,str):
            from l4_json_output import parse
            args=parse(args)
        if not isinstance(args,dict) or set(args)-set(schema["function"]["parameters"]["properties"]):
            raise ValueError("invalid_l4_native_args")
        Draft202012Validator(schema["function"]["parameters"]).validate(args)
        return {"action":"search",**args,"call_id":cid}
    if choice["finish_reason"]!="stop" or calls:raise ValueError("invalid_l4_native_finish")
    from l4_json_output import parse
    decision=parse(message["content"])
    if not isinstance(decision,dict) or decision.get("action") not in ("keep","compact"):
        raise ValueError("invalid_l4_final_json")
    return decision
