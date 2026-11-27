"""Operator-owned role selection. Connection metadata and credentials are separate."""

import json
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit

ROLE_FILE = Path("/opt/mio-yuexi/reme/model-roles.json")
CREDENTIAL_DIR = Path("/var/lib/mio-yuexi-reme/model-credentials")
ROLES = {"reasoning": {"tools"}, "review": {"json"}, "compression": {"json"}}
PROTOCOLS = {"openai_chat", "deepseek_chat"}


def load_json(path, *, credential=False):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode) or info.st_size > 16000
            or info.st_mode & (0o077 if credential else 0o022)
            or info.st_uid not in ((0, os.geteuid()) if credential else (0,))
        ):
            raise PermissionError("unsafe model role file")
        return json.load(stream)


def roles():
    try:
        data = load_json(ROLE_FILE)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or set(data) - ROLES.keys():
        raise ValueError("invalid model role mapping")
    return {role: validate(role, config) for role, config in data.items()}


def validate(role, config):
    if not isinstance(config, dict) or set(config) != {"protocol", "base_url", "model", "credential", "capabilities"}:
        raise ValueError("invalid model role fields")
    url = urlsplit(config["base_url"])
    capabilities = config["capabilities"]
    if (
        config["protocol"] not in PROTOCOLS
        or url.scheme != "https" or not url.hostname or url.username or url.password
        or url.query or url.fragment
        or not isinstance(config["model"], str) or not config["model"].strip() or len(config["model"]) > 128
        or not isinstance(capabilities, list) or not all(item in ("tools", "json") for item in capabilities)
        or not ROLES[role] <= set(capabilities)
        or not isinstance(config["credential"], str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", config["credential"])
    ):
        raise ValueError("invalid model role settings")
    return config


def credential(config):
    data = load_json(CREDENTIAL_DIR / (config["credential"] + ".json"), credential=True)
    if (
        not isinstance(data, dict) or set(data) != {"api_key"}
        or not isinstance(data["api_key"], str) or not 1 <= len(data["api_key"]) <= 4096
        or any(ord(char) < 33 or ord(char) > 126 for char in data["api_key"])
    ):
        raise ValueError("invalid model credential")
    return data["api_key"]
