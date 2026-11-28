"""Operator-owned role selection. Connection metadata and credentials are separate."""

import json
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit

ROLE_FILE = Path("/opt/mio-yuexi/reme/model-roles.json")
MANAGED_FILE = Path("/var/lib/mio-yuexi-reme/model-roles-sites.json")
CREDENTIAL_DIR = Path("/var/lib/mio-yuexi-reme/model-credentials")
MANAGED_CREDENTIAL_DIR = Path("/var/lib/mio-yuexi-reme/model-credentials-sites")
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


def read_roles(path, *, managed=False):
    try:
        data = load_json(path, credential=managed)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or set(data) - ROLES.keys():
        raise ValueError("invalid model role mapping")
    return {role: validate(role, config) for role, config in data.items()}


def managed_roles():
    return read_roles(MANAGED_FILE, managed=True)


def roles():
    result={**read_roles(ROLE_FILE), **managed_roles()}
    # Operator-approved role policy migration: the old compression role is JSON-only.
    # Native tool capability is restricted by model_roles.response_for to search_l4.
    if "compression" in result:
        current=result["compression"]
        result["compression"]=validate("compression",dict(current,capabilities=sorted(set(current["capabilities"])|{"tools"})))
    return result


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


def validate_key(key):
    if (
        not isinstance(key, str) or not 1 <= len(key) <= 4096
        or any(ord(char) < 33 or ord(char) > 126 for char in key)
    ):
        raise ValueError("invalid model credential")
    return key


def credential(config):
    ref = config["credential"]
    directory = MANAGED_CREDENTIAL_DIR if re.fullmatch(r"sites-[a-f0-9]{32}", ref) else CREDENTIAL_DIR
    data = load_json(directory / (ref + ".json"), credential=True)
    if not isinstance(data, dict) or set(data) != {"api_key"}:
        raise ValueError("invalid model credential")
    return validate_key(data["api_key"])
