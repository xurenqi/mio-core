"""Layer limits and L3 scheduling policy for the existing signed memory flow."""

from dataclasses import dataclass
import re

L2_CHARACTER_LIMIT = 1500
L3_2_HARD_LIMIT = 5000
L4_READ_TOKEN_LIMIT = 8000
EPISODIC_FILENAME = re.compile(r"auto-[a-f0-9]{32}\.md")


@dataclass(frozen=True)
class MaintenanceCursor:
    """Successful chat count at the last maintenance for each threshold."""

    at_2000: int = 0
    at_3000: int = 0


def maintenance_threshold(tokens, completed_turns, cursor, *, cooldown_2000, cooldown_3000):
    """Select maintenance after a successful chat, independently of L3.2 writes."""
    if (
        tokens < 0 or completed_turns < 1
        or not 0 <= cursor.at_2000 <= completed_turns
        or not 0 <= cursor.at_3000 <= completed_turns
        or cooldown_2000 < 1 or cooldown_3000 < 1
    ):
        raise ValueError("invalid L3 maintenance state")
    if tokens >= 4000:
        return 4000
    if tokens >= 3000 and completed_turns - cursor.at_3000 >= cooldown_3000:
        return 3000
    if tokens >= 2000 and completed_turns - cursor.at_2000 >= cooldown_2000:
        return 2000
    return None


def l3_write_allowed(current_tokens, projected_tokens):
    """Permit a reduction of legacy over-limit data without permitting growth."""
    if current_tokens < 0 or projected_tokens < 0:
        raise ValueError("invalid L3 token total")
    return projected_tokens <= L3_2_HARD_LIMIT or projected_tokens < current_tokens


def protected_turn_start(rows, count_text, reserve):
    """Return the start of the complete recent turns reserved for L3.1."""
    if reserve < 1 or len(rows) % 2:
        raise ValueError("invalid L3.1 turn reserve")
    start = len(rows)
    remaining = reserve
    while start >= 2:
        size = sum(count_text(row["content"]) + 6 for row in rows[start - 2:start])
        if start != len(rows) and size > remaining:
            break
        start -= 2
        remaining -= size
    return start


def episodic_tokens(documents, count_text):
    """Count current automatic episodic records without charging other layers."""
    return sum(count_text(content) for name, content in documents.items()
               if EPISODIC_FILENAME.fullmatch(name))
