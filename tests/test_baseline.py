"""baseline.py tests. A fake Groq client is used everywhere: no network, no API key."""
import copy
import json
import pickle
import runpy
from types import SimpleNamespace

import groq
import httpx
import pytest

import baseline
import runner
from baseline import LLMReply


class FakeGroq:
    """Stands in for groq.Groq; records every call and returns a canned reply.
    `cached` mirrors Groq's usage: None -> prompt_tokens_details is null, int -> cached_tokens.
    `errors` maps a user message to the exception that call should raise."""
    instances = []
    reply = "Keep it refrigerated and finish within 7 days."
    cached = None
    model = "openai/gpt-oss-120b"
    errors = {}

    def __init__(self, api_key, max_retries=None):
        self.api_key = api_key
        self.max_retries = max_retries
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        FakeGroq.instances.append(self)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        user = kwargs["messages"][1]["content"]
        if user in self.errors:
            raise self.errors[user]
        details = None if self.cached is None else SimpleNamespace(cached_tokens=self.cached)
        return SimpleNamespace(
            model=self.model,
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.reply))],
            usage=SimpleNamespace(prompt_tokens=321, completion_tokens=12, total_tokens=333,
                                  prompt_tokens_details=details),
        )


@pytest.fixture(autouse=True)
def fake_groq(monkeypatch):
    # Every test gets a fresh, fake client; a real Groq() can never be built.
    FakeGroq.instances = []
    monkeypatch.setattr(FakeGroq, "errors", {})
    monkeypatch.setattr(baseline, "Groq", FakeGroq)
    monkeypatch.setattr(groq, "Groq", FakeGroq)  # for runpy, which re-imports `from groq import Groq`
    monkeypatch.setattr(baseline, "_client", None)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")


def test_call_llm_returns_text_and_provider_token_counts():
    text, tok_in, tok_out = baseline.call_llm("SYS", "How long does cold brew last?")
    assert text == "Keep it refrigerated and finish within 7 days."
    assert (tok_in, tok_out) == (321, 12)  # straight from usage, not estimated


def test_call_llm_still_returns_exactly_the_starter_3_tuple():
    reply = baseline.call_llm("s", "u")
    assert isinstance(reply, tuple) and len(reply) == 3
    assert reply == ("Keep it refrigerated and finish within 7 days.", 321, 12)


def test_call_llm_sends_system_then_user_with_model_and_temperature_zero():
    baseline.call_llm("SYS", "USER")
    (call,) = FakeGroq.instances[0].calls
    assert call["model"] == baseline.MODEL
    assert call["temperature"] == 0
    assert call["messages"] == [{"role": "system", "content": "SYS"},
                                {"role": "user", "content": "USER"}]


def test_client_built_once_with_key_from_env_and_no_sdk_retries():
    baseline.call_llm("s", "u")
    baseline.call_llm("s", "u")
    assert len(FakeGroq.instances) == 1
    assert FakeGroq.instances[0].api_key == "test-key"
    assert FakeGroq.instances[0].max_retries == 0  # retry waits must stay outside the timers


def test_missing_key_exits_with_clear_message(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(SystemExit, match="GROQ_API_KEY is not set"):
        baseline.call_llm("s", "u")
    assert FakeGroq.instances == []  # failed before any client was built


def test_empty_key_counts_as_missing(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")  # what an unfilled .env line gives
    with pytest.raises(SystemExit, match="GROQ_API_KEY is not set"):
        baseline.call_llm("s", "u")


# --- optional model override (used only by brewbuddy.py's routing)

def test_model_override_is_sent_to_groq():
    baseline.call_llm("s", "u", model="openai/gpt-oss-20b")
    assert FakeGroq.instances[0].calls[0]["model"] == "openai/gpt-oss-20b"


def test_answer_never_overrides_the_model():
    baseline.answer("u")
    assert FakeGroq.instances[0].calls[0]["model"] == baseline.MODEL


# --- model recorded from the response

def test_model_comes_from_the_response_not_the_request(monkeypatch):
    monkeypatch.setattr(FakeGroq, "model", "openai/gpt-oss-120b-served-variant")
    assert baseline.call_llm("s", "u").model == "openai/gpt-oss-120b-served-variant"


# --- LLMReply

def _sample_reply():
    return LLMReply("Cold brew costs ₹540.", 1500, 300, 1024, "openai/gpt-oss-120b")


@pytest.mark.parametrize("clone", [
    copy.copy,
    copy.deepcopy,
    *[lambda r, p=p: pickle.loads(pickle.dumps(r, protocol=p))
      for p in range(2, pickle.HIGHEST_PROTOCOL + 1)],
])
def test_llmreply_survives_copy_deepcopy_and_pickle(clone):
    original = _sample_reply()
    c = clone(original)
    assert type(c) is LLMReply
    assert c == original == ("Cold brew costs ₹540.", 1500, 300)
    assert (c.cached_input_tokens, c.model) == (1024, "openai/gpt-oss-120b")


def test_llmreply_tuple_behaviour():
    r = _sample_reply()
    text, tok_in, tok_out = r
    assert (text, tok_in, tok_out) == ("Cold brew costs ₹540.", 1500, 300)
    assert len(r) == 3 and isinstance(r, tuple) and r[1] == 1500
    assert json.loads(json.dumps(r, ensure_ascii=False)) == ["Cold brew costs ₹540.", 1500, 300]


# --- cached tokens

def test_cached_tokens_read_from_response(monkeypatch):
    monkeypatch.setattr(FakeGroq, "cached", 256)
    assert baseline.call_llm("s", "u").cached_input_tokens == 256


def test_zero_cached_tokens(monkeypatch):
    monkeypatch.setattr(FakeGroq, "cached", 0)
    assert baseline.call_llm("s", "u").cached_input_tokens == 0


def test_missing_cache_details_recorded_as_zero():
    # FakeGroq.cached is None -> prompt_tokens_details is null, as in the real calls so far
    assert baseline.call_llm("s", "u").cached_input_tokens == 0


def test_cached_count_belongs_to_its_own_call(monkeypatch):
    monkeypatch.setattr(FakeGroq, "cached", 0)
    first = baseline.call_llm("s", "u")
    monkeypatch.setattr(FakeGroq, "cached", 300)
    second = baseline.call_llm("s", "u")
    assert (first.cached_input_tokens, second.cached_input_tokens) == (0, 300)


# --- answer()

def _write_kb(tmp_path):
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb" / "kb-001.yaml").write_text("- id: kb-001\n  text: storage fact", encoding="utf-8")
    (tmp_path / "kb" / "kb-002.yaml").write_text("- id: kb-002\n  text: brewing fact", encoding="utf-8")


ROW_KEYS = {"question", "answer", "model", "input_tokens", "cached_input_tokens",
            "output_tokens", "latency_s", "total_latency_s"}


def test_answer_sends_whole_kb_and_records_all_fields(tmp_path, monkeypatch):
    _write_kb(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(FakeGroq, "cached", 200)

    result = baseline.answer("How do I make cold brew?")

    (call,) = FakeGroq.instances[0].calls
    system = call["messages"][0]["content"]
    assert "storage fact" in system and "brewing fact" in system  # whole KB, every time
    assert system == baseline.SYSTEM_PROMPT.format(kb=baseline.load_kb())  # prompt unchanged
    assert call["messages"][1]["content"] == "How do I make cold brew?"
    assert set(result) == ROW_KEYS
    assert result["model"] == "openai/gpt-oss-120b"
    assert (result["input_tokens"], result["cached_input_tokens"], result["output_tokens"]) == (321, 200, 12)


def test_answer_records_zero_when_cache_details_missing(tmp_path, monkeypatch):
    _write_kb(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert baseline.answer("q")["cached_input_tokens"] == 0


def test_latency_is_llm_call_only_and_total_includes_load_kb(tmp_path, monkeypatch):
    _write_kb(tmp_path)
    monkeypatch.chdir(tmp_path)
    # time.time() is read: total start, LLM start, LLM end, total end
    clock = iter([100.0, 101.5, 103.0, 103.0])
    monkeypatch.setattr(baseline.time, "time", lambda: next(clock))
    result = baseline.answer("q")
    assert result["latency_s"] == 1.5         # call_llm only (starter definition)
    assert result["total_latency_s"] == 3.0   # load_kb + call_llm


# --- __main__ (through runner.run_eval)

@pytest.fixture
def no_sleep(monkeypatch):
    sleeps = []
    monkeypatch.setattr(runner.time, "sleep", sleeps.append)
    return sleeps


def _run_main(tmp_path, monkeypatch, reply, questions="Q one?\n\nQ two?\n"):
    _write_kb(tmp_path)
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "questions.txt").write_text(questions, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(FakeGroq, "reply", reply)
    runpy.run_path(baseline.__file__, run_name="__main__")
    return json.loads((tmp_path / "results_baseline.json").read_text(encoding="utf-8"))


def test_main_skips_blank_lines_paces_and_writes_results(tmp_path, monkeypatch, no_sleep):
    results = _run_main(tmp_path, monkeypatch, "plain ascii answer")
    assert [r["question"] for r in results] == ["Q one?", "Q two?"]
    assert all(r["cached_input_tokens"] == 0 and r["model"] == "openai/gpt-oss-120b" for r in results)
    assert all(r["attempts"] == 1 and r["error"] is None for r in results)
    assert no_sleep == [runner.PACING_S]  # one pause, between the two questions


def test_main_writes_rupee_symbol(tmp_path, monkeypatch, no_sleep):
    # Regression: the starter code opened the results file without encoding="utf-8",
    # so on Windows (cp1252) a ₹ in any answer crashed the run after all API calls were spent.
    results = _run_main(tmp_path, monkeypatch, "The 6-pack costs ₹540.")
    assert results[0]["answer"] == "The 6-pack costs ₹540."


def test_main_failed_question_is_an_error_row_with_the_same_fields(tmp_path, monkeypatch, no_sleep):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    err = groq.RateLimitError("rate limited", response=httpx.Response(429, request=req), body=None)
    monkeypatch.setattr(FakeGroq, "errors", {"Q two?": err})

    ok, failed = _run_main(tmp_path, monkeypatch, "fine")

    assert set(ok) == set(failed) == ROW_KEYS | {"attempts", "error"}
    assert ok["answer"] == "fine" and ok["error"] is None
    assert failed["answer"] is None and failed["output_tokens"] is None and failed["latency_s"] is None
    assert failed["attempts"] == runner.MAX_RETRIES + 1 and failed["error"].startswith("RateLimitError")
