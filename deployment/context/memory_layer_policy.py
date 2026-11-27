"""Layer limits and L3 scheduling policy for the existing signed memory flow."""

from dataclasses import dataclass

L2_CHARACTER_LIMIT = 1500
L3_HARD_LIMIT = 5000
L4_READ_TOKEN_LIMIT = 8000


@dataclass(frozen=True)
class MaintenanceCursor:
    """Last committed L3 write count serviced at each independent threshold."""

    at_2000: int = 0
    at_3000: int = 0


def maintenance_threshold(tokens, write_count, cursor, *, cooldown_2000, cooldown_3000):
    """Pick one eligible tier for a newly committed L3 write."""
    if (
        not 0 <= tokens <= L3_HARD_LIMIT or write_count < 1
        or not 0 <= cursor.at_2000 <= write_count
        or not 0 <= cursor.at_3000 <= write_count
        or cooldown_2000 < 1 or cooldown_3000 < 1
    ):
        raise ValueError("invalid L3 maintenance state")
    if tokens >= 4000:
        return 4000
    if tokens >= 3000 and write_count - cursor.at_3000 >= cooldown_3000:
        return 3000
    if tokens >= 2000 and write_count - cursor.at_2000 >= cooldown_2000:
        return 2000
    return None


def l3_write_allowed(current_tokens, projected_tokens):
    """Permit a reduction of legacy over-limit data without permitting growth."""
    if current_tokens < 0 or projected_tokens < 0:
        raise ValueError("invalid L3 token total")
    return projected_tokens <= L3_HARD_LIMIT or projected_tokens < current_tokens
