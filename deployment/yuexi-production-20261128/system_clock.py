"""Shared UTC wall clock for domain timestamps; not a scheduler or lease clock."""
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

def now():
    return time.time()

def stamp(value=None):
    return datetime.fromtimestamp(now() if value is None else value,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def absolute(value):
    """Require an explicit, offset-aware timestamp; reject relative or naive times."""
    if not isinstance(value,str) or "T" not in value:
        raise ValueError("absolute offset-aware ISO timestamp required")
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("explicit UTC offset required")
    return result.astimezone(timezone.utc).timestamp()

def local(value,zone):
    """Display an absolute timestamp in an explicit IANA time zone."""
    return datetime.fromtimestamp(value,ZoneInfo(zone)).isoformat(timespec="seconds")
