import pytest

from cost import cost_usd, row_cost_usd, usage_counts

M = "openai/gpt-oss-120b"

# Real usage returned by Groq for this model on 2026-12-12 ("Say hello" test call).
REAL_USAGE = {"completion_tokens": 98, "prompt_tokens": 93, "total_tokens": 191,
              "completion_time": 0.20218033, "completion_tokens_details": {"reasoning_tokens": 82},
              "prompt_time": 0.014009165, "prompt_tokens_details": None,
              "queue_time": 0.320207334, "total_time": 0.216189495}

# Cache-hit example from https://console.groq.com/docs/prompt-caching (prompt = total - completion).
DOCS_CACHED_USAGE = {"prompt_tokens": 6458 - 1817, "completion_tokens": 1817, "total_tokens": 6458,
                     "prompt_tokens_details": {"cached_tokens": 4608}}


# --- normal input and output tokens

def test_one_million_each_costs_input_plus_output_price():
    assert cost_usd(1_000_000, 1_000_000, model=M) == pytest.approx(0.33 + 0.71)


def test_real_call_cost():
    tin, cached, tout = usage_counts(REAL_USAGE)
    assert cost_usd(tin, tout, cached, model=M) == pytest.approx((93 * 0.33 + 98 * 0.71) / 1e6)


def test_reasoning_tokens_are_part_of_output_not_added_again():
    assert usage_counts(REAL_USAGE) == (93, 0, 98)  # not 98 + 82, not 98 - 82


# --- cached input tokens

def test_cached_tokens_billed_at_cached_price_rest_at_full_price():
    expected = (500 * 0.33 + 1500 * 0.17 + 100 * 0.71) / 1e6
    assert cost_usd(2000, 100, 1500, model=M) == pytest.approx(expected)


def test_docs_cache_hit_example():
    tin, cached, tout = usage_counts(DOCS_CACHED_USAGE)
    assert (tin, cached, tout) == (4641, 4608, 1817)
    expected = (33 * 0.33 + 4608 * 0.17 + 1817 * 0.71) / 1e6
    assert cost_usd(tin, tout, cached, model=M) == pytest.approx(expected)


def test_fully_cached_input():
    assert cost_usd(1_000_000, 0, 1_000_000, model=M) == pytest.approx(0.17)


# --- zero cached tokens

def test_zero_cached_same_as_not_passing_it():
    assert cost_usd(1234, 56, 0, model=M) == cost_usd(1234, 56, model=M)


def test_cached_tokens_zero_reported():
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 0}}
    assert usage_counts(usage) == (10, 0, 5)


def test_no_details_means_no_cache_hit_reported():
    assert usage_counts({"prompt_tokens": 10, "completion_tokens": 5}) == (10, 0, 5)


def test_zero_tokens_costs_zero():
    assert cost_usd(0, 0, model=M) == 0


# --- missing or invalid usage data: raise, never default to 0

@pytest.mark.parametrize("usage", [
    None,
    "not a dict",
    {},
    {"completion_tokens": 5},                                   # prompt_tokens missing
    {"prompt_tokens": 10},                                      # completion_tokens missing
    {"prompt_tokens": None, "completion_tokens": 5},
    {"prompt_tokens": "10", "completion_tokens": 5},
    {"prompt_tokens": 10.0, "completion_tokens": 5},
    {"prompt_tokens": True, "completion_tokens": 5},
    {"prompt_tokens": -1, "completion_tokens": 5},
    {"prompt_tokens": 10, "completion_tokens": 5, "prompt_tokens_details": {}},  # cached_tokens missing
    {"prompt_tokens": 10, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": None}},
    {"prompt_tokens": 10, "completion_tokens": 5, "prompt_tokens_details": "4608"},
])
def test_usage_counts_rejects_missing_or_invalid(usage):
    with pytest.raises(ValueError):
        usage_counts(usage)


@pytest.mark.parametrize("args", [
    (None, 5, 0),
    (10, None, 0),
    (10, 5, None),
    (10, -5, 0),
    (10, 5, 11),        # more cached than total input
    (10.5, 5, 0),
])
def test_cost_rejects_invalid_counts(args):
    with pytest.raises(ValueError):
        cost_usd(*args, model=M)


# --- result rows (what compare.py will cost)

def _row(**overrides):
    row = {"question": "q", "answer": "a", "model": M, "input_tokens": 2000, "cached_input_tokens": 1500,
           "output_tokens": 100, "latency_s": 1.0, "total_latency_s": 1.1, "attempts": 1, "error": None}
    row.update(overrides)
    return row


def test_row_with_cached_tokens():
    assert row_cost_usd(_row()) == pytest.approx((500 * 0.33 + 1500 * 0.17 + 100 * 0.71) / 1e6)


def test_row_with_zero_cached_tokens():
    assert row_cost_usd(_row(cached_input_tokens=0)) == pytest.approx((2000 * 0.33 + 100 * 0.71) / 1e6)


def test_row_without_cached_field_is_rejected_not_assumed():
    row = _row()
    del row["cached_input_tokens"]  # e.g. a results file written before this field existed
    with pytest.raises(ValueError):
        row_cost_usd(row)


def test_skipped_llm_row_costs_zero():
    assert row_cost_usd(_row(input_tokens=0, cached_input_tokens=0, output_tokens=0)) == 0


def test_skipped_row_without_model_costs_zero():
    # brewbuddy.py's order-status skip: no LLM call, so no model and zero tokens
    skipped = _row(model=None, input_tokens=0, cached_input_tokens=0, output_tokens=0, latency_s=0.0)
    assert row_cost_usd(skipped) == 0.0


@pytest.mark.parametrize("zeros_but", [{"output_tokens": 1}, {"input_tokens": False}, {"cached_input_tokens": None}])
def test_missing_model_with_any_tokens_still_rejected(zeros_but):
    row = _row(model=None, input_tokens=0, cached_input_tokens=0, output_tokens=0)
    row.update(zeros_but)
    with pytest.raises(ValueError):
        row_cost_usd(row)


@pytest.mark.parametrize("model", ["MISSING", None, "", 123])
def test_row_without_recorded_model_is_rejected_not_defaulted(model):
    row = _row(model=model)
    if model == "MISSING":
        del row["model"]
    with pytest.raises(ValueError, match="no recorded model"):
        row_cost_usd(row)


def test_row_priced_by_its_own_model():
    with pytest.raises(ValueError, match="no verified price"):
        row_cost_usd(_row(model="qwen/qwen3.8-27b"))  # never silently priced as gpt-oss-120b


def test_error_row_from_failed_request_cannot_be_costed():
    error_row = _row(answer=None, model=None, input_tokens=None, cached_input_tokens=None,
                     output_tokens=None, latency_s=None, total_latency_s=None, attempts=3,
                     error="RateLimitError: boom")
    with pytest.raises(ValueError):
        row_cost_usd(error_row)


def test_cost_rejects_model_without_verified_price():
    with pytest.raises(ValueError, match="no verified price"):
        cost_usd(10, 5, model="qwen/qwen3.8-27b")


def test_small_model_has_its_own_verified_price():
    # https://console.groq.com/docs/model/openai/gpt-oss-20b, verified 2026-12-12
    assert cost_usd(1_000_000, 1_000_000, 500_000, model="openai/gpt-oss-20b") == \
        pytest.approx(0.5 * 0.17 + 0.5 * 0.09 + 0.36)


def test_row_priced_by_its_own_model_small_vs_big():
    small = row_cost_usd(_row(model="openai/gpt-oss-20b"))
    big = row_cost_usd(_row(model=M))
    assert 0 < small < big
