"""Layer limits and L3 scheduling policy for the existing signed memory flow."""

from dataclasses import dataclass
import re

from memory_layer_config import LayerSettings

L2_CHARACTER_LIMIT = 1500
L4_READ_TOKEN_LIMIT = 8000
EPISODIC_FILENAME = re.compile(r"auto-[a-f0-9]{32}\.md")


@dataclass(frozen=True)
class MaintenanceCursor:
    """Successful chat count at the last maintenance for each threshold."""

    at_2000: int = 0
    at_3000: int = 0


def maintenance_threshold(tokens, completed_turns, cursor, settings: LayerSettings):
    """Select one maintenance check after a successful chat."""
    if (
        tokens < 0 or completed_turns < 1
        or not 0 <= cursor.at_2000 <= completed_turns
        or not 0 <= cursor.at_3000 <= completed_turns
    ):
        raise ValueError("invalid L3 maintenance state")
    # Mandatory attempt, not a capacity limit. Preserve the original independent cooldowns.
    if tokens >= settings.l3_2_hard_limit:
        return 5000
    if tokens >= settings.threshold_4000:
        return 4000
    if tokens >= settings.threshold_3000 and completed_turns - cursor.at_3000 >= settings.cooldown_3000:
        return 3000
    if tokens >= settings.threshold_2000 and completed_turns - cursor.at_2000 >= settings.cooldown_2000:
        return 2000
    return None


def l3_write_allowed(current_tokens, projected_tokens, settings: LayerSettings):
    """Capacity is a maintenance trigger, not a prohibition on valid L3.2 growth."""
    return type(current_tokens) is int and type(projected_tokens) is int and current_tokens >= 0 and projected_tokens >= 0


def protected_turn_start(rows, recent_turns):
    """Keep the configured number of complete turns intact even above the budget."""
    if recent_turns < 1 or len(rows) % 2:
        raise ValueError("invalid L3.1 turn reserve")
    return max(0, len(rows) - 2 * recent_turns)


def episodic_tokens(documents, count_text):
    """Count current automatic episodic records without charging other layers."""
    return sum(count_text(content) for name, content in documents.items()
               if EPISODIC_FILENAME.fullmatch(name))
