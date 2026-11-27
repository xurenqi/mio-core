"""Operator configuration for the existing layered memory runtime."""

import json
from dataclasses import dataclass, fields
from pathlib import Path

CONFIG = Path("/opt/mio-yuexi/reme/memory-layers.json")


@dataclass(frozen=True)
class LayerSettings:
    recent_turns: int = 5
    cooldown_2000: int = 10
    cooldown_3000: int = 5
    threshold_2000: int = 2000
    threshold_3000: int = 3000
    threshold_4000: int = 4000
    l3_2_hard_limit: int = 5000

    def __post_init__(self):
        if any(type(getattr(self, field.name)) is not int or getattr(self, field.name) < 1
               for field in fields(self)):
            raise ValueError("memory layer settings must be positive integers")
        if not self.threshold_2000 < self.threshold_3000 < self.threshold_4000 < self.l3_2_hard_limit:
            raise ValueError("memory maintenance thresholds must be increasing")


def layer_settings():
    try:
        raw = CONFIG.read_text(encoding="utf-8")
    except FileNotFoundError:
        return LayerSettings()
    return LayerSettings(**json.loads(raw))
