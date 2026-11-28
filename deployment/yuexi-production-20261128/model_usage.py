"""Task-scoped model receipts. The ledger contains only numeric usage and role metadata."""

from contextvars import ContextVar

receipts = ContextVar("model_usage_receipts", default=None)


def sample(role, usage, elapsed_ms, model=None):
    usage = usage if isinstance(usage, dict) else {}
    provider = "configured"
    if isinstance(model, str):
        for prefix, label in (("deepseek", "deepseek"), ("qwen", "qwen")):
            if model.lower().startswith(prefix):
                provider = label
                break

    def numeric(*keys):
        return next((usage[k] for k in keys if type(usage.get(k)) is int and usage[k] >= 0), None)

    return {
        "role": role, "provider": provider,
        "input": numeric("input_tokens", "prompt_tokens"),
        "output": numeric("output_tokens", "completion_tokens"),
        "elapsed_ms": elapsed_ms,
    }


def record(entry):
    ledger = receipts.get()
    if ledger is not None:
        ledger.append(entry)
