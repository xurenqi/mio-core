"""Shared UTC wall clock for domain timestamps; not a scheduler or lease clock."""
import re
import time
from datetime import datetime, timedelta, timezone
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


BEIJING = timezone(timedelta(hours=8))

def beijing(value):
    """Display an epoch timestamp in fixed UTC+8, retaining fractional evidence times."""
    return None if value is None else datetime.fromtimestamp(value, BEIJING).isoformat()

def beijing_absolute(value):
    """Interpret a local ISO date and clock time as Beijing time exactly once."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:[.][0-9]{1,6})?)?", value):
        raise ValueError("Beijing local ISO date and time required")
    return datetime.fromisoformat(value).replace(tzinfo=BEIJING).timestamp()
