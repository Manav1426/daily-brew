"""compare.py: the README results tables, built only from results_*.json and the user's blind scores.

    python compare.py               print the tables
    python compare.py --make-sheet  write a scoring sheet for every version not on a sheet yet
                                    (round 1: eval/scoring_sheet.md + eval/scores.csv; round 2: *_round2.*)
"""
import csv
import json
import os
import random
import sys
from statistics import mean

import cost
from runner import load_questions

VERSIONS = [("Baseline", "results_baseline.json"),
            ("Mine", "results_mine.json"),
            ("Mine without routing (ablation)", "results_mine_noroute.json"),
            ("Mine v2 (top 4, KB order)", "results_mine_v2.json")]
# (sheet, key, scores) per scoring round. A scored round is never rewritten; new versions go to the next round.
ROUNDS = [("eval/scoring_sheet.md", "eval/scoring_key.json", "eval/scores.csv"),
          ("eval/scoring_sheet_round2.md", "eval/scoring_key_round2.json", "eval/scores_round2.csv")]


def load_runs():
    """[(version, rows)] for every results file that exists; all must hold the same questions, in order."""
    questions = load_questions()
    runs = []
    for name, path in VERSIONS:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                rows = json.load(f)
            if [r["question"] for r in rows] != questions:
                raise SystemExit(f"{path}: questions differ from eval/questions.txt (text or order)")
            runs.append((name, rows))
    if not runs:
        raise SystemExit("No results files yet: run baseline.py and brewbuddy.py first.")
    return runs


def _avg(rows, key):
    return mean(r[key] for r in rows) if rows else None


def inr_per_1000(costs_usd):
    return 1000 * mean(costs_usd) * cost.USD_INR if costs_usd else None


def stats(rows):
    """Error rows are left out of every average (and counted). Skipped questions count as 0 tokens."""
    ok = [r for r in rows if r["error"] is None]
    llm = [r for r in ok if r["model"] is not None]
    return {
        "answered": len(ok), "errors": len(rows) - len(ok), "llm_calls": len(llm),
        "in": _avg(ok, "input_tokens"), "cached": _avg(ok, "cached_input_tokens"), "out": _avg(ok, "output_tokens"),
        "in_llm": _avg(llm, "input_tokens"), "out_llm": _avg(llm, "output_tokens"),
        "inr": inr_per_1000([cost.row_cost_usd(r) for r in ok]),
        # what the same tokens would cost if Groq had reported no cache hits at all
        "inr_no_cache": inr_per_1000([cost.row_cost_usd({**r, "cached_input_tokens": 0}) for r in ok]),
        "latency": _avg(llm, "latency_s"),          # LLM call only, LLM calls only
        "total_latency": _avg(ok, "total_latency_s"),  # whole answer(), every answered question
    }


def parse_expected(path="eval/expected.md"):
    """{n: (must, must_not)} from the expected-answers table."""
    rows = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 5 and cells[0].isdigit():
                rows[int(cells[0])] = (cells[2], cells[3])
    return rows


def _existing_keys():
    """[(key_path, scores_path, key)] for every round whose key file exists."""
    found = []
    for _, key_path, scores_path in ROUNDS:
        if os.path.exists(key_path):
            with open(key_path, encoding="utf-8") as f:
                found.append((key_path, scores_path, json.load(f)))
    return found


def make_sheet(runs):
    """Answers grouped by question, shuffled, version hidden behind ids like 07B. The key is a separate file.
    Only versions that are on no earlier sheet are included, in the first unused round."""
    done = {k["version"] for _, _, key in _existing_keys() for k in key.values()}
    runs = [(name, rows) for name, rows in runs if name not in done]
    if not runs:
        raise SystemExit("Every version with results is already on a scoring sheet: nothing to add.")
    free = [r for r in ROUNDS if not any(os.path.exists(p) for p in r)]
    if not free:
        raise SystemExit("No unused scoring round left: refusing to overwrite a sheet that may already be scored.")
    sheet_path, key_path, scores_path = free[0]
    expected = parse_expected()
    rng = random.SystemRandom()  # not reproducible on purpose: the order can't be rebuilt from the code
    key, ids = {}, []
    lines = ["# Scoring sheet", "",
             f"Score each answer **1 = good, 0 = bad** in `{scores_path}`, using only the rules in "
             "`eval/expected.md` (every MUST met, no MUST NOT broken, nothing invented).",
             f"Do not open `{key_path}` until every answer is scored.", ""]
    if len(runs) == 1:
        lines += ["**Note:** this sheet holds a single version, so it is not blind across versions.", ""]
    for n, question in enumerate(load_questions(), 1):
        must, must_not = expected[n]
        lines += [f"## Q{n}. {question}", "", f"- **MUST:** {must}", f"- **MUST NOT:** {must_not}", ""]
        entries = [(name, rows[n - 1]) for name, rows in runs]
        rng.shuffle(entries)
        for letter, (name, row) in zip("ABCDEFG", entries):
            answer_id = f"{n:02d}{letter}"
            key[answer_id] = {"version": name, "n": n, "answer": row["answer"]}
            ids.append(answer_id)
            text = row["answer"] if row["error"] is None else f"[REQUEST FAILED: {row['error']}] (always bad)"
            lines += [f"**{answer_id}**", ""] + ["> " + line for line in text.splitlines()] + [""]
    with open(sheet_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(key_path, "w", encoding="utf-8") as f:
        json.dump(key, f, ensure_ascii=False, indent=2)
    with open(scores_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "good", "note"])
        writer.writerows([answer_id, "", ""] for answer_id in ids)
    print(f"wrote {sheet_path} ({len(ids)} answers), {scores_path} (to fill in) and {key_path} (don't open until done)")


def good_counts(runs):
    """{version: good answers} for versions whose answers are all scored; others are left out ("pending")."""
    counts = {}
    for key_path, scores_path, key in _existing_keys():
        if not os.path.exists(scores_path):
            continue
        with open(scores_path, encoding="utf-8", newline="") as f:
            scores = {r["id"]: r["good"].strip() for r in csv.DictReader(f)}
        for name, rows in runs:
            ids = [i for i, k in key.items() if k["version"] == name]
            if not ids:
                continue
            for i in ids:
                if rows[key[i]["n"] - 1]["answer"] != key[i]["answer"]:
                    raise SystemExit(f"{key_path} does not match the current results for {name}: the sheet is stale.")
            if len(ids) != len(rows) or any(scores.get(i) not in ("0", "1") for i in ids):
                continue
            # a failed request is never a good answer, whatever was typed
            counts[name] = sum(scores[i] == "1" and rows[key[i]["n"] - 1]["error"] is None for i in ids)
    return counts


def _fmt(value, digits=0):
    return "n/a" if value is None else f"{value:,.{digits}f}"


def tables(runs):
    good = good_counts(runs)
    s = {name: stats(rows) for name, rows in runs}
    base = s.get("Baseline")
    out = ["| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) "
           "| Avg latency (s) | Good answers (/15) |",
           "|---|---|---|---|---|---|"]
    for name, rows in runs:
        v = s[name]
        out.append(f"| {name} | {_fmt(v['in'])} | {_fmt(v['out'])} | {_fmt(v['inr'], 2)} "
                   f"| {_fmt(v['latency'], 2)} | {good.get(name, 'pending')} |")
    out += ["", "| Version | Answered / errors | LLM calls | Avg cached input tokens "
            "| Avg input / output tokens, LLM calls only | ₹ per 1,000 with no cache discount "
            "| Cost vs baseline | Avg total latency (s) |",
            "|---|---|---|---|---|---|---|---|"]
    for name, rows in runs:
        v = s[name]
        vs = "n/a" if not base or not base["inr"] or v["inr"] is None else f"{v['inr'] / base['inr'] - 1:+.0%}"
        out.append(f"| {name} | {v['answered']} / {v['errors']} | {v['llm_calls']} | {_fmt(v['cached'])} "
                   f"| {_fmt(v['in_llm'])} / {_fmt(v['out_llm'])} | {_fmt(v['inr_no_cache'], 2)} "
                   f"| {vs} | {_fmt(v['total_latency'], 2)} |")
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the Windows console (cp1252) can't print ₹
    runs = load_runs()
    if "--make-sheet" in sys.argv[1:]:
        make_sheet(runs)
    else:
        print(tables(runs))
