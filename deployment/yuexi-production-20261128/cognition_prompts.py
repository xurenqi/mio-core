"""Load exactly one operator-maintained prompt for the requested role."""

from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent / "cognition-prompts"
FILES = {
    "ds_l0": "ds-l0.txt", "ds_l1": "ds-l1.txt",
    "qwen_l2": "qwen-l2-l0.txt", "qwen_l32": "qwen-l32-l0.txt",
}


def prompt(role):
    return (DIRECTORY / FILES[role]).read_text(encoding="utf-8").strip()
