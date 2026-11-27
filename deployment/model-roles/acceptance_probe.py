"""Probe AgentScope's installed OpenAI-compatible adapter with no external network."""

import asyncio
import json
from unittest.mock import patch

import httpx

import model_roles


async def main():
    config = {"protocol": "openai_chat", "base_url": "https://isolated.invalid/v1",
              "model": "unit-model", "credential": "fixture", "capabilities": ["tools", "json"]}
    requests = []

    async def echo(http_request):
        data = json.loads(http_request.content)
        requests.append(data)
        assert http_request.url.path == "/v1/chat/completions"
        assert data["model"] == "unit-model"
        first = len(requests) == 1
        answer = {"role": "assistant", "content": None if first else '{"decision":"approved"}'}
        if first:
            assert data["tools"][0]["function"]["name"] == "test"
            answer["tool_calls"] = [{"id": "fixture", "type": "function",
                                     "function": {"name": "test", "arguments": '{"n":7}'}}]
        else:
            assert data["response_format"] == {"type": "json_object"}
        return httpx.Response(200, json={
            "id": "fixture", "object": "chat.completion", "created": 1700000000,
            "model": "unit-model", "choices": [{
                "index": 0, "finish_reason": "tool_calls" if first else "stop",
                "message": answer,
            }], "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        })

    with patch.object(model_roles, "credential", return_value="isolated-fixture"):
        transport = httpx.MockTransport(echo)
        original = [{"role": "user", "content": "test"}]
        tool = {"type": "function", "function": {"name": "test", "description": "test",
                                                "parameters": {"type": "object"}}}
        first = await model_roles.native_request(config, {"messages": original, "tools": [tool],
            "max_tokens": 64}, transport=transport)
        call = first["choices"][0]
        assert call["finish_reason"] == "tool_calls"
        assert call["message"]["tool_calls"][0]["function"]["arguments"] == '{"n":7}'
        second = await model_roles.native_request(config, {"messages": [*original, call["message"],
            {"role": "tool", "tool_call_id": "fixture", "content": "7"}],
            "max_tokens": 64, "response_format": {"type": "json_object"}}, transport=transport)
        assert second["choices"][0]["finish_reason"] == "stop"
        assert requests[1]["messages"][-1]["role"] == "tool"
        assert json.loads(second["choices"][0]["message"]["content"]) == {"decision": "approved"}
    print(json.dumps({"adapter": "OpenAIChatModel", "calls": len(requests),
                      "tool_roundtrip": True, "json": True, "usage_observed": bool(second["usage"])}))


if __name__ == "__main__":
    asyncio.run(main())
