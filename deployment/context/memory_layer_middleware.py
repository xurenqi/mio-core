"""Native AgentScope hook for operator-maintained, read-only L0 and L1."""

from pathlib import Path

from agentscope.middleware import MiddlewareBase

from context_adapter import Instructions


class ReadOnlyMemoryLayers(MiddlewareBase):
    def __init__(self, operator_directory: Path):
        self.operator_directory = operator_directory

    def read(self):
        return Instructions(
            (self.operator_directory / "core_instructions.txt").read_text(encoding="utf-8"),
            (self.operator_directory / "identity.txt").read_text(encoding="utf-8"),
        )

    async def on_system_prompt(self, agent, current_prompt):
        return self.read().render() + "\n\n" + current_prompt
