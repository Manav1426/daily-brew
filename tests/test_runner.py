"""runner.run_eval tests: pacing, retries, error rows, saving. No network, no real sleeping."""
import json

import groq
import httpx
import pytest

import runner

REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def status_error(cls, status, headers=None):
    return cls("boom", response=httpx.Response(status, headers=headers or {}, request=REQ), body=None)


@pytest.fixture
def events(monkeypatch):
    """Ordered log of answer() calls and sleeps, so we can see where every wait happens."""
    log = []
    monkeypatch.setattr(runner.time, "sleep", lambda s: log.append(("sleep", s)))
    return log


@pytest.fixture
def qfile(tmp_path):
    p = tmp_path / "questions.txt"
    p.write_text("  q1  \n\nq2\nq3\n", encoding="utf-8")
    return p


def make_answer(events, failures=None):
    """answer() stand-in. failures: {question: [exception, ...]} raised on successive attempts."""
    failures = {q: list(errs) for q, errs in (failures or {}).items()}

    def answer(question):
        events.append(("answer", question))
        if failures.get(question):
            raise failures[question].pop(0)
        return {"question": question, "answer": f"A:{question}", "model": "m",
                "input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5,
                "latency_s": 1.0, "total_latency_s": 1.1}
    return answer


def run(tmp_path, qfile, answer):
    out = tmp_path / "results.json"
    results = runner.run_eval(answer, str(out), str(qfile))
    return results, json.loads(out.read_text(encoding="utf-8"))


def test_load_questions_strips_and_skips_blank_lines(qfile):
    assert runner.load_questions(str(qfile)) == ["q1", "q2", "q3"]


def test_pacing_happens_between_questions_never_inside_answer(tmp_path, qfile, events):
    results, saved = run(tmp_path, qfile, make_answer(events))
    assert events == [("answer", "q1"), ("sleep", 15), ("answer", "q2"), ("sleep", 15), ("answer", "q3")]
    assert runner.PACING_S == 15
    assert saved == results and [r["attempts"] for r in results] == [1, 1, 1]
    assert all(r["error"] is None for r in results)


def test_rate_limit_retried_after_retry_after_header(tmp_path, qfile, events):
    err = status_error(groq.RateLimitError, 429, {"retry-after": "7"})
    results, _ = run(tmp_path, qfile, make_answer(events, {"q2": [err]}))
    assert events[2:5] == [("answer", "q2"), ("sleep", 7.0), ("answer", "q2")]
    assert results[1]["attempts"] == 2 and results[1]["error"] is None and results[1]["answer"] == "A:q2"


def test_connection_and_5xx_errors_retried_with_default_wait(tmp_path, qfile, events):
    errs = [groq.APIConnectionError(request=REQ), status_error(groq.InternalServerError, 503)]
    results, _ = run(tmp_path, qfile, make_answer(events, {"q1": errs}))
    assert events[:5] == [("answer", "q1"), ("sleep", runner.RETRY_WAIT_S),
                          ("answer", "q1"), ("sleep", runner.RETRY_WAIT_S), ("answer", "q1")]
    assert results[0]["attempts"] == 3 and results[0]["error"] is None


def test_retries_exhausted_gives_error_row_and_run_continues(tmp_path, qfile, events):
    errs = [status_error(groq.RateLimitError, 429)] * 3
    results, saved = run(tmp_path, qfile, make_answer(events, {"q2": errs}))
    failed = saved[1]
    assert failed["question"] == "q2" and failed["answer"] is None
    assert all(failed[k] is None for k in ("model", "input_tokens", "cached_input_tokens",
                                           "output_tokens", "latency_s", "total_latency_s"))
    assert failed["attempts"] == 3 and failed["error"].startswith("RateLimitError")
    assert saved[2]["answer"] == "A:q3"  # later questions still answered


def test_non_retryable_api_error_is_not_retried(tmp_path, qfile, events):
    results, _ = run(tmp_path, qfile, make_answer(events, {"q1": [status_error(groq.NotFoundError, 404)]}))
    assert events[:2] == [("answer", "q1"), ("sleep", 15)]  # straight on to pacing, no retry
    assert results[0]["attempts"] == 1 and results[0]["error"].startswith("NotFoundError")


def test_unexpected_exception_stops_run_but_keeps_saved_rows(tmp_path, qfile, events):
    out = tmp_path / "results.json"
    with pytest.raises(KeyError):
        runner.run_eval(make_answer(events, {"q2": [KeyError("bug")]}), str(out), str(qfile))
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert [r["question"] for r in saved] == ["q1"]


def test_existing_results_file_is_never_overwritten(tmp_path, qfile, events):
    out = tmp_path / "results.json"
    out.write_text("[\"earlier measured run\"]", encoding="utf-8")
    with pytest.raises(SystemExit, match="already exists"):
        runner.run_eval(make_answer(events), str(out), str(qfile))
    assert out.read_text(encoding="utf-8") == "[\"earlier measured run\"]"
    assert events == []  # nothing was called


def test_no_temp_file_left_behind(tmp_path, qfile, events):
    run(tmp_path, qfile, make_answer(events))
    assert not list(tmp_path.glob("*.tmp"))


def test_real_sdk_429_surfaces_once_and_runner_retries_outside_timer(tmp_path, monkeypatch, events):
    """Real groq.Groq client with a mocked HTTP transport (no network): the SDK must not retry
    on its own (that wait would be inside latency_s); the runner retries after retry-after."""
    import baseline
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"retry-after": "2"},
                                  json={"error": {"message": "Rate limit reached", "type": "tokens"}})
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "openai/gpt-oss-120b",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "Finish within 7 days."}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280,
                      "prompt_tokens_details": {"cached_tokens": 1024}}})

    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(baseline, "_client", None)
    real_groq = groq.Groq
    monkeypatch.setattr(baseline, "Groq", lambda **kw: real_groq(
        **kw, http_client=httpx.Client(transport=httpx.MockTransport(handler))))
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb" / "kb-001.yaml").write_text("- id: kb-001\n  text: fact", encoding="utf-8")
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "questions.txt").write_text("How long does cold brew last?\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    (row,) = runner.run_eval(baseline.answer, "results_baseline.json")

    assert len(requests) == 2                 # one 429, one success: no hidden SDK retry
    assert events == [("sleep", 2.0)]         # runner waited retry-after, between answer() calls
    assert (row["attempts"], row["error"]) == (2, None)
    assert (row["model"], row["input_tokens"], row["cached_input_tokens"], row["output_tokens"]) == \
        ("openai/gpt-oss-120b", 1200, 1024, 80)
