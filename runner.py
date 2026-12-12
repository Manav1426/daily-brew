"""Runs the eval for baseline.py and brewbuddy.py in exactly the same way.

Every wait (pacing and retry backoff) happens here, between answer() calls, so it is never
inside latency_s or total_latency_s, which answer() measures itself.
"""
import json
import os
import time

import groq

PACING_S = 15        # between questions; 4 calls/min stays under the Free plan's 8K tokens/min
MAX_RETRIES = 2      # so at most 3 attempts per question
RETRY_WAIT_S = 30    # when the error gives no retry-after header
RETRYABLE = (groq.RateLimitError, groq.InternalServerError, groq.APIConnectionError)


def load_questions(path="eval/questions.txt"):
    # same expression as the starter code's __main__
    return [q.strip() for q in open(path, encoding="utf-8") if q.strip()]


def _retry_wait(err):
    response = getattr(err, "response", None)
    header = response.headers.get("retry-after") if response is not None else None
    try:
        return max(float(header), 1.0)
    except (TypeError, ValueError):
        return RETRY_WAIT_S


def _save(results, path):
    # write then rename, so a crash mid-write never destroys rows already saved
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _error_row(question, attempts, err):
    # a failed request is never an answer: no text, no tokens, no latency
    return {"question": question, "answer": None, "model": None,
            "input_tokens": None, "cached_input_tokens": None, "output_tokens": None,
            "latency_s": None, "total_latency_s": None,
            "attempts": attempts, "error": f"{type(err).__name__}: {err}"}


def run_eval(answer, out_path, questions_path="eval/questions.txt"):
    if os.path.exists(out_path):
        raise SystemExit(f"{out_path} already exists. Move or delete it first; "
                         "a measured run is never overwritten.")
    questions = load_questions(questions_path)
    results = []
    for n, question in enumerate(questions, 1):
        if n > 1:
            time.sleep(PACING_S)
        for attempt in range(1, MAX_RETRIES + 2):
            try:
                row = answer(question)
                row.update(attempts=attempt, error=None)
                break
            except RETRYABLE as err:
                if attempt > MAX_RETRIES:
                    row = _error_row(question, attempt, err)
                    break
                wait = _retry_wait(err)
                print(f"[{n}/{len(questions)}] {type(err).__name__}, retry {attempt} in {wait:g}s")
                time.sleep(wait)
            except groq.APIError as err:  # 400/401/404...: retrying will not help
                row = _error_row(question, attempt, err)
                break
        results.append(row)
        _save(results, out_path)  # after every question; other exceptions stop the run, rows so far stay saved
        print(f"[{n}/{len(questions)}] {'ERROR ' + row['error'] if row['error'] else 'ok'}"
              f" (attempts: {row['attempts']})")
    return results
