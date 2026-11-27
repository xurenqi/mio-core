"""Owner-only settings for the installed model roles over the signed bridge."""

import json
import os
import tempfile
import time
import uuid
from urllib.error import HTTPError
from urllib.parse import urlsplit

import model_role_config as config

DEFAULT_ORIGINS = {
    "https://api.deepseek.com", "https://open.bigmodel.cn", "https://api.openai.com",
    "https://api.moonshot.cn", "https://api.moonshot.ai", "https://api.siliconflow.cn",
    "https://api.siliconflow.com", "https://dashscope.aliyuncs.com",
}


def approved_base_url(value):
    parsed = urlsplit(value)
    origin = f"{parsed.scheme}://{parsed.netloc.lower()}"
    extra = config.ROLE_FILE.with_name("model-role-origins.json")
    try:
        permitted = DEFAULT_ORIGINS | set(config.load_json(extra))
    except FileNotFoundError:
        permitted = DEFAULT_ORIGINS
    if origin not in permitted:
        raise ValueError("endpoint origin is not approved")
    if parsed.path.endswith("/chat/completions"):
        raise ValueError("use the API base URL")


def atomic_json(path, value):
    descriptor, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def public():
    combined = config.roles()
    managed = config.managed_roles()
    output = {}
    for role in config.ROLES:
        current = combined.get(role)
        output[role] = (
            {"configured": True, "managed": role in managed,
             **{name: current[name] for name in ("model", "protocol", "base_url")}}
            if current else {"configured": False, "managed": False}
        )
    return output


def save(role, data):
    if set(data) != {"action", "role", "model", "base_url", "protocol", "key"}:
        raise ValueError("invalid model role form")
    key = data["key"]
    if not isinstance(key, str) or len(key) > 2048:
        raise ValueError("invalid credential")
    approved_base_url(data["base_url"])
    managed = config.managed_roles()
    previous = managed.get(role)
    if not key and not (previous and previous["base_url"] == data["base_url"]):
        raise ValueError("new endpoints need a new credential")
    if key:
        config.validate_key(key)
    ref = "sites-" + uuid.uuid4().hex if key else previous["credential"]
    new = config.validate(role, {
        "model": data["model"], "base_url": data["base_url"], "protocol": data["protocol"],
        "credential": ref, "capabilities": sorted(config.ROLES[role]),
    })
    if key:
        config.MANAGED_CREDENTIAL_DIR.mkdir(mode=0o700, exist_ok=True)
        atomic_json(config.MANAGED_CREDENTIAL_DIR / (ref + ".json"), {"api_key": key})
    managed[role] = new
    atomic_json(config.MANAGED_FILE, managed)


def test(role, expires):
    from model_roles import response_for

    current = config.roles().get(role)
    if not current:
        return {"state": "not_configured"}
    if time.time() >= expires:
        return {"state": "expired"}
    started = time.monotonic()
    request = {
        "messages": [{"role": "system", "content": "This is a synthetic connection test."}],
        "max_tokens": 128,
    }
    if role == "reasoning":
        request["messages"].append({
            "role": "user", "content": "Call the connection_probe tool once with no arguments. Do not answer directly.",
        })
        request["tools"] = [{"type": "function", "function": {
            "name": "connection_probe", "description": "Synthetic tool, never executed.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        }}]
    else:
        request["messages"].append({
            "role": "user", "content": 'Return exactly one JSON object: {"ok":true}',
        })
        request["response_format"] = {"type": "json_object"}
    try:
        result = response_for(role, request, profile=current)
        choice = result["choices"][0]
        message = choice["message"]
        if role == "reasoning":
            calls = message["tool_calls"]
            ok = (choice["finish_reason"] == "tool_calls" and len(calls) == 1
                  and calls[0]["function"]["name"] == "connection_probe"
                  and json.loads(calls[0]["function"]["arguments"]) == {})
        else:
            ok = choice["finish_reason"] == "stop" and json.loads(message["content"]) == {"ok": True}
        return {"state": "done" if ok else "capability_check_failed",
                "elapsed_ms": round((time.monotonic() - started) * 1000)}
    except Exception as error:
        status = getattr(error, "status_code", None)
        if isinstance(error, HTTPError):
            status = error.code
        return {"state": "connection_failed",
                "http_status": status if type(status) is int and 400 <= status <= 599 else None}


def handle(queue, owner, envelope):
    request = envelope["role_request"]
    if not isinstance(request, dict):
        raise ValueError("invalid model role request")
    action, role = request.get("action"), request.get("role")
    epoch = envelope["grant"]["epoch"]
    expires = envelope["grant"]["expires"]

    def authorize():
        queue.auth(owner, "read" if action in ("read", "test") else "write", epoch)
        if time.time() >= expires:
            raise PermissionError("model settings permit expired")

    with queue.tx():
        authorize()
        if action == "read" and set(request) == {"action"}:
            return {"state": "done", "roles": public()}
        if role not in config.ROLES:
            raise ValueError("unknown model role")
        if action == "save":
            try:
                save(role, request)
            except ValueError:
                return {"state": "invalid_settings"}
            return {"state": "done"}
        if action == "reset" and set(request) == {"action", "role"}:
            managed = config.managed_roles()
            if role in managed:
                del managed[role]
                atomic_json(config.MANAGED_FILE, managed)
            return {"state": "done"}
        if action != "test" or set(request) != {"action", "role"}:
            raise ValueError("invalid model role operation")
    result = test(role, expires)
    with queue.tx():
        # The request was dispatched on a fresh lease; do not return any result after revocation.
        grant = queue.one("SELECT * FROM grants WHERE owner=?", owner)
        if not grant or not grant["active"] or grant["epoch"] != epoch:
            raise PermissionError("model settings authorization changed")
    return result
