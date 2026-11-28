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
    l32_keyword_filter: bool = True
    l32_document_protection: bool = True
    l32_history_state_block: bool = True
    l32_auto_replan: bool = True
    l32_require_savings: bool = True
    l32_hide_reference_metadata: bool = True

    def __post_init__(self):
        for field in fields(self):
            value=getattr(self,field.name)
            if type(field.default) is bool:
                if type(value) is not bool:
                    raise ValueError("memory policy switches must be booleans")
            elif type(value) is not int or value < 1:
                raise ValueError("memory layer settings must be positive integers")
        if not self.threshold_2000 < self.threshold_3000 < self.threshold_4000 < self.l3_2_hard_limit:
            raise ValueError("memory maintenance thresholds must be increasing")


def layer_settings():
    try:
        raw = CONFIG.read_text(encoding="utf-8")
    except FileNotFoundError:
        return LayerSettings()
    return LayerSettings(**json.loads(raw))
