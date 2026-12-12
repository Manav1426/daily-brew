"""compare.py tests on small hand-made results files: no API calls."""
import csv
import json
import shutil

import pytest

import compare
import cost

BIG, SMALL = "openai/gpt-oss-120b", "openai/gpt-oss-20b"
QUESTIONS = ["How do I make cold brew at home?", "My order hasn't arrived.", "Who won the IPL?"]


def row(q, model=BIG, tin=1000, cached=0, tout=100, lat=1.0, total=1.1, error=None, **extra):
    r = {"question": q, "answer": f"answer to {q}", "model": model, "input_tokens": tin,
         "cached_input_tokens": cached, "output_tokens": tout, "latency_s": lat, "total_latency_s": total,
         "attempts": 1, "error": error, **extra}
    if error:
        r.update(answer=None, model=None, input_tokens=None, cached_input_tokens=None, output_tokens=None,
                 latency_s=None, total_latency_s=None, attempts=3)
    return r


def skip_row(q):
    return row(q, model=None, tin=0, tout=0, lat=0.0, total=0.0, route="skip", retrieved_ids=[])


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "questions.txt").write_text("\n".join(QUESTIONS) + "\n", encoding="utf-8")
    shutil.copy("eval/expected.md", tmp_path / "eval" / "expected.md")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)


def test_skipped_rows_count_as_zero_and_llm_only_averages_exclude_them():
    rows = [row(QUESTIONS[0], tin=1200, tout=300, lat=2.0, total=2.1), skip_row(QUESTIONS[1]),
            row(QUESTIONS[2], tin=600, tout=100, lat=1.0, total=1.1)]
    s = compare.stats(rows)
    assert (s["in"], s["out"]) == (600, pytest.approx(400 / 3))     # 3 answered, skip = 0 tokens
    assert (s["in_llm"], s["out_llm"]) == (900, 200)                # LLM calls only
    assert s["latency"] == 1.5                                      # skip's 0.0 not averaged in
    assert s["total_latency"] == pytest.approx((2.1 + 0.0 + 1.1) / 3)
    assert s["llm_calls"] == 2


def test_cost_per_1000_uses_each_rows_own_model_and_rupee_rate():
    rows = [row("a", model=BIG, tin=1000, tout=100), row("b", model=SMALL, tin=1000, tout=100)]
    expected = 1000 * (cost.cost_usd(1000, 100, model=BIG) + cost.cost_usd(1000, 100, model=SMALL)) / 2 * cost.USD_INR
    assert compare.stats(rows)["inr"] == pytest.approx(expected)


def test_no_cache_cost_prices_cached_tokens_at_full_price():
    s = compare.stats([row("a", tin=1000, cached=800, tout=100)])
    assert s["inr_no_cache"] == pytest.approx(1000 * cost.cost_usd(1000, 100, model=BIG) * cost.USD_INR)
    assert s["inr"] < s["inr_no_cache"]


def test_error_rows_excluded_from_averages_and_counted():
    s = compare.stats([row("a", tin=1000), row("b", error="RateLimitError: boom")])
    assert (s["answered"], s["errors"], s["in"]) == (1, 1, 1000)


def test_runs_must_hold_the_same_questions_in_order(repo):
    write("results_baseline.json", [row(q) for q in QUESTIONS])
    write("results_mine.json", [row(q) for q in reversed(QUESTIONS)])
    with pytest.raises(SystemExit, match="questions differ"):
        compare.load_runs()


def test_no_results_is_a_clear_error(repo):
    with pytest.raises(SystemExit, match="No results"):
        compare.load_runs()


def _two_runs():
    write("results_baseline.json", [row(q) for q in QUESTIONS])
    write("results_mine.json", [row(QUESTIONS[0], model=SMALL), skip_row(QUESTIONS[1]),
                                row(QUESTIONS[2], error="APIConnectionError: down")])
    return compare.load_runs()


def test_sheet_hides_versions_and_scores_fill_the_table(repo):
    runs = _two_runs()
    compare.make_sheet(runs)
    sheet = (repo / "eval" / "scoring_sheet.md").read_text(encoding="utf-8")
    assert "Baseline" not in sheet and "Mine" not in sheet and "gpt-oss" not in sheet
    assert "REQUEST FAILED" in sheet and "MUST NOT" in sheet
    assert "pending" in compare.tables(runs)  # nothing scored yet

    key = json.loads((repo / "eval" / "scoring_key.json").read_text(encoding="utf-8"))
    with open(repo / "eval" / "scores.csv", encoding="utf-8", newline="") as f:
        ids = [r["id"] for r in csv.DictReader(f)]
    assert sorted(ids) == sorted(key) and len(ids) == 6
    with open(repo / "eval" / "scores.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "good", "note"])
        w.writerows([i, "1", ""] for i in ids)  # even the failed request marked good...
    assert compare.good_counts(runs) == {"Baseline": 3, "Mine": 2}  # ...is never counted


def test_partly_scored_version_stays_pending(repo):
    runs = _two_runs()
    compare.make_sheet(runs)
    with open(repo / "eval" / "scores.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rows[0]["good"] = "1"
    with open(repo / "eval" / "scores.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "good", "note"])
        w.writeheader()
        w.writerows(rows)
    assert compare.good_counts(runs) == {}


def test_sheet_is_never_overwritten(repo):
    runs = _two_runs()
    compare.make_sheet(runs)
    with pytest.raises(SystemExit, match="already on a scoring sheet"):
        compare.make_sheet(runs)


def _score_all(path, value="1"):
    with open(path, encoding="utf-8", newline="") as f:
        ids = [r["id"] for r in csv.DictReader(f)]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "good", "note"])
        w.writerows([i, value, ""] for i in ids)


def test_new_version_goes_to_round_2_and_round_1_is_untouched(repo):
    compare.make_sheet(_two_runs())
    _score_all(repo / "eval" / "scores.csv")
    before = {p: (repo / "eval" / p).read_bytes() for p in ("scoring_sheet.md", "scoring_key.json", "scores.csv")}
    write("results_mine_v2.json", [row(q, model=SMALL) for q in QUESTIONS])
    runs = compare.load_runs()
    compare.make_sheet(runs)
    assert {p: (repo / "eval" / p).read_bytes() for p in before} == before
    key2 = json.loads((repo / "eval" / "scoring_key_round2.json").read_text(encoding="utf-8"))
    assert {k["version"] for k in key2.values()} == {"Mine v2 (top 4, KB order)"}
    assert "not blind across versions" in (repo / "eval" / "scoring_sheet_round2.md").read_text(encoding="utf-8")
    assert compare.good_counts(runs) == {"Baseline": 3, "Mine": 2}  # v2 pending until round 2 is scored
    _score_all(repo / "eval" / "scores_round2.csv", "0")
    assert compare.good_counts(runs) == {"Baseline": 3, "Mine": 2, "Mine v2 (top 4, KB order)": 0}


def test_no_unused_round_left(repo, monkeypatch):
    monkeypatch.setattr(compare, "ROUNDS", compare.ROUNDS[:1])
    compare.make_sheet(_two_runs())
    write("results_mine_v2.json", [row(q) for q in QUESTIONS])
    with pytest.raises(SystemExit, match="No unused scoring round"):
        compare.make_sheet(compare.load_runs())


def test_stale_key_is_detected(repo):
    runs = _two_runs()
    compare.make_sheet(runs)
    runs[0][1][0]["answer"] = "a different answer"
    with pytest.raises(SystemExit, match="stale"):
        compare.good_counts(runs)


def test_table_has_the_required_columns(repo):
    table = compare.tables(_two_runs())
    assert ("| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) "
            "| Avg latency (s) | Good answers (/15) |") in table
    assert "| Mine | 2 / 1 | 1 |" in table  # answered = 1 LLM call + 1 skip; 1 error row
