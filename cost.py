"""Cost of one LLM call, from the usage numbers Groq reports. No API calls here."""

# USD per 1M tokens. Source: https://console.groq.com/docs/model/openai/gpt-oss-120b
# ("PRICING: Input $0.33, Cached Input $0.17, Output $0.71"), verified 2026-12-12.
# openai/gpt-oss-20b: https://console.groq.com/docs/model/openai/gpt-oss-20b
# ("PRICING: Input $0.17, Cached Input $0.09, Output $0.36"), verified 2026-12-12.
# Caching is automatic for both models and cannot be disabled; a cache hit is billed at the
# cached price: https://console.groq.com/docs/prompt-caching, verified 2026-12-12.
PRICES_USD_PER_M = {
    "openai/gpt-oss-120b": {"input": 0.33, "cached_input": 0.17, "output": 0.71},
    "openai/gpt-oss-20b": {"input": 0.17, "cached_input": 0.09, "output": 0.36},
}

# Mid-market rate, https://www.x-rates.com/calculator/?from=USD&to=INR&amount=1
# ("1.00 USD = 92.431892 INR", Dec 12, 2026 10:11 UTC).
USD_INR = 92.431892


def _count(container, key):
    value = container.get(key)
    if type(value) is not int or value < 0:  # rejects None, bool, float, str
        raise ValueError(f"usage field {key!r} is missing or not a non-negative int: {value!r}")
    return value


def usage_counts(usage):
    """(input_tokens, cached_input_tokens, output_tokens) from a Groq usage dict
    (resp.usage.model_dump()). Raises ValueError rather than guessing a missing count.

    cached_tokens is part of prompt_tokens. When prompt_tokens_details is absent, no cache
    hit was reported, so all input is billed at the full price.
    completion_tokens already includes reasoning tokens (completion_tokens_details is only
    a breakdown), so it is used as is.
    """
    if not isinstance(usage, dict):
        raise ValueError(f"usage must be a dict, got {type(usage).__name__}")
    details = usage.get("prompt_tokens_details")
    if details is not None and not isinstance(details, dict):
        raise ValueError(f"prompt_tokens_details must be a dict or null: {details!r}")
    cached = 0 if details is None else _count(details, "cached_tokens")
    return _count(usage, "prompt_tokens"), cached, _count(usage, "completion_tokens")


def cost_usd(input_tokens, output_tokens, cached_input_tokens=0, *, model):
    """USD for one call. input_tokens is the total input, cached part included."""
    counts = {"input_tokens": input_tokens, "output_tokens": output_tokens,
              "cached_input_tokens": cached_input_tokens}
    for key in counts:
        _count(counts, key)
    if cached_input_tokens > input_tokens:
        raise ValueError(f"cached_input_tokens ({cached_input_tokens}) > input_tokens ({input_tokens})")
    if model not in PRICES_USD_PER_M:
        raise ValueError(f"no verified price for model {model!r}")
    p = PRICES_USD_PER_M[model]
    return ((input_tokens - cached_input_tokens) * p["input"]
            + cached_input_tokens * p["cached_input"]
            + output_tokens * p["output"]) / 1_000_000


def row_cost_usd(row):
    """USD for one result row (results_baseline.json / results_mine.json), priced by the model
    recorded in that row. Raises instead of guessing when the model or any token count is
    missing, e.g. an error row (failed request) or a results file from before these fields."""
    model = row.get("model")
    counts = (row.get("input_tokens"), row.get("output_tokens"), row.get("cached_input_tokens"))
    if model is None and all(type(c) is int and c == 0 for c in counts):
        return 0.0  # skipped question (brewbuddy.py): no LLM call, no model, nothing billed
    if not isinstance(model, str) or not model:
        raise ValueError(f"row has no recorded model: {model!r}")
    return cost_usd(row.get("input_tokens"), row.get("output_tokens"),
                    row.get("cached_input_tokens"), model=model)
