"""Task-scoped model receipts. The ledger contains only numeric usage and role metadata."""

from contextvars import ContextVar

receipts = ContextVar("model_usage_receipts", default=None)


def _base_sample(role, usage, elapsed_ms, model=None):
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


def sample(role, usage, elapsed_ms, model=None):
    """Preserve reported counters. Unknown provider data stays null, not zero."""
    from math import isfinite
    u=usage if isinstance(usage,dict) else {}
    out=_base_sample(role,u,elapsed_ms,model)
    def count(value):
        return value if type(value) is int and value>=0 else None
    def amount(value):
        return value if type(value) in (int,float) and isfinite(value) and value>=0 else None
    prompt=count(u.get("prompt_tokens"))
    hit=count(u.get("prompt_cache_hit_tokens"))
    miss=count(u.get("prompt_cache_miss_tokens"))
    details=u.get("prompt_tokens_details")
    if hit is None and isinstance(details,dict):
        hit=count(details.get("cached_tokens"))
    # Derive missing complement only when the provider actually reports the hit/miss.
    if prompt is not None:
        if hit is None and miss is not None and miss<=prompt:hit=prompt-miss
        if miss is None and hit is not None and hit<=prompt:miss=prompt-hit
        if ((hit is not None and hit>prompt) or (miss is not None and miss>prompt)
            or (hit is not None and miss is not None and hit+miss!=prompt)):
            hit=miss=None
    out.update(model=model if isinstance(model,str) else None,cache_hit=hit,cache_miss=miss,
               cache_hit_rate=hit/prompt if hit is not None and prompt else None,
               cache_source="reported_or_complement" if hit is not None or miss is not None else None)
    # No invented currency or tariff. Only preserve explicit provider-reported cost.
    cost=amount(u.get("cost"))
    currency=u.get("currency")
    out.update(reported_cost=cost if isinstance(currency,str) and currency in ("CNY","USD") else None,
               cost_currency=currency if cost is not None and currency in ("CNY","USD") else None)
    return out
