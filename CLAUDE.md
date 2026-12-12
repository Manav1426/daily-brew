# CLAUDE.md — Daily Brew take-home (Part B + Part C)

Instructions for AI coding tools working in this repo. Read this file fully before any change.

## 1. Purpose and scope

Take-home assignment for a tech intern role, built around a made-up D2C coffee brand, "Daily Brew".
The reviewers judge **how well the AI was directed and checked**, and whether the **numbers are honest**.
A small thing done well beats a big thing half done.

In scope:
- **Part B (mandatory):** make the "Brew Buddy" assistant cheaper without making answers worse, and prove it with measured numbers against the given `baseline.py`.
- **Part C (chosen over Part A):** an internal "Where is my order?" tool for the support team.

Out of scope (do not build unless the user asks): Part A, real message sending, authentication, deployment, extra features not listed below.

## 2. Mandatory requirements (checklist)

Submission:
- [ ] Public/shared GitHub repo
- [ ] `CLAUDE.md` at root (this file)
- [ ] `/ai-logs/` — exported AI session transcripts (raw is fine)
- [ ] `AI_NOTES.md` — 3 real AI mistakes and how they were caught/fixed; 1 decision made against the AI and why
- [ ] `README.md` — run in under 5 minutes, results, what to do with another week, Part C 1-lakh-orders answer
- [ ] `.env.example`; no keys in the repo; total API spend well under ₹200
- [ ] 5-minute video (done by the user)

Part B:
- [ ] `/kb`: the 5 given entries (kb-001…kb-005, text unchanged) + 10–15 more on brewing, storage, caffeine, products, offers, orders
- [ ] `baseline.py`: starter code copied as given; only `call_llm` filled in; returns `(answer_text, input_tokens, output_tokens)` from the provider's reported usage
- [ ] `eval/questions.txt`: 15 questions incl. 1–2 medical, 1 off-topic, 1 angry customer, 2 Hinglish, 1 the KB can't answer
- [ ] `eval/expected.md`: one line per question on what a good answer contains
- [ ] At least one cost technique, with the reason for choosing it (chosen: retrieval + order-status skip + model routing; routing user-approved 2026-12-12)
- [ ] README table: Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (/15), for Baseline and Mine
- [ ] Cost formula shown (price per million tokens × tokens)
- Bonus (optional): LLM-as-judge, Dubai/second-country paragraph or config

Part C:
- [ ] Script that grows `orders.csv` to ~1,000 realistic rows (keeps the 4 given rows)
- [ ] Search by phone, order ID or AWB → all of that customer's orders, newest first
- [ ] Each open ticket: customer's latest order + suggested reply by status (packed/shipped/delivered/returned), editable before sending
- [ ] Flags: orders shipped > 7 days ago and not delivered; customers with > 1 open ticket
- [ ] README answer: would search stay fast at 1 lakh orders, which index/data structure, why (SQLite used = bonus)

## 3. Technology stack

| Concern | Choice | Reason |
|---|---|---|
| Language | Python 3.13 (3.10+ should work) | Baseline is Python; one language for both parts |
| LLM provider | Groq, via the `groq` SDK | Free tier, fast, reports token usage |
| Model | `openai/gpt-oss-120b` for the baseline (every call) | Biggest chat model on the Groq key (`llama-3.3-70b-versatile` was retired: 404 on 2026-12-12). Baseline "always uses a big model". It is a reasoning model: hidden reasoning tokens are billed and included in `completion_tokens` |
| Routing (mine) | `openai/gpt-oss-20b` by default; `openai/gpt-oss-120b` for health and complaint questions (keyword rules) | User decision 2026-12-12: the small model is about half the price; sensitive questions keep the big one. A third run, `--no-routing` (all 120b), isolates how much routing adds on top of retrieval + skip |
| Retrieval | Hand-written BM25 over KB entries (stdlib only), top 3 | ~20 lines, no dependency, fully explainable in the live round |
| Skip LLM | Rule-based detector for order-*status* questions → fixed hand-over reply | Zero tokens for a common question type the KB says to hand over anyway |
| Part C storage | SQLite (stdlib `sqlite3`), loaded from CSV at startup | Real indexes for the 1-lakh answer; CSV stays the source of truth |
| Part C UI | Command line (`argparse`, stdlib) | User decision 2026-12-12 (replaces the earlier Flask plan): the assignment allows a CLI, and it keeps Part C small. Editing = keep / replace / stop prompt per ticket |
| Config/env | `python-dotenv` | Load `.env` locally |
| Tests | `pytest` | |

Dependencies are exactly: `groq`, `flask`, `python-dotenv`, `pytest` (pinned in `requirements.txt`). Flask is unused since Part C became a CLI; remove it only with the user's approval. **Ask before adding any other.**

Not used, on purpose: app-level answer caching (the 15 eval questions never repeat, so it would show no honest saving; user decision 2026-12-12), embeddings, ORMs, JS frameworks. Groq's own prompt caching still happens automatically, can't be turned off, and is measured (see §6).

## 4. Directory structure (planned — update when files are added or removed)

```
/
├── CLAUDE.md
├── README.md
├── AI_NOTES.md
├── .env.example            # GROQ_API_KEY=, GROQ_MODEL=
├── .gitignore              # .env, __pycache__/, *.db, *.tmp, .venv/
├── requirements.txt
├── ai-logs/                # exported session transcripts
├── kb/                     # one entry per file: kb-001.yaml … (id, topic, text)
├── eval/
│   ├── questions.txt       # 15 questions, one per line — FROZEN after first commit
│   ├── expected.md         # one line per question — FROZEN after first commit
│   ├── scoring_sheet.md    # blind sheet: answers shuffled per question, version hidden (compare.py --make-sheet)
│   ├── scoring_key.json    # answer id → version; not opened until scoring is done
│   ├── scores.csv          # blind hand scores: id,good(1/0),note — USER fills this
│   └── *_round2.*          # second scoring round for versions added after round 1 (v2) — USER fills scores
├── baseline.py             # starter code + call_llm; approved exceptions listed in §6
├── runner.py               # shared eval loop: pacing, retries, error rows, incremental save
├── brewbuddy.py            # improved version: order-status skip, BM25 top 3, model routing; imports call_llm
├── cost.py                 # verified prices + USD_INR (source, date); usage_counts(), cost_usd(), row_cost_usd()
├── compare.py              # results_*.json + blind scores → README tables; --make-sheet writes the blind sheet
├── results_baseline.json   # generated by baseline.py
├── results_mine.json       # generated by brewbuddy.py
├── results_mine_noroute.json  # generated by brewbuddy.py --no-routing (ablation, v1 settings)
├── results_mine_v2.json   # generated by brewbuddy.py --out results_mine_v2.json (v2: top 4, KB order)
├── support_tool/
│   ├── __init__.py         # makes `python -m support_tool.…` work from the repo root
│   ├── generate_data.py    # grows orders.csv/tickets.csv; fixed random seed; keeps the given rows
│   ├── data/orders.csv     # generated: 1,000 orders (given schema + shipped_at)
│   ├── data/tickets.csv    # generated: 67 tickets
│   ├── store.py            # CSV → in-memory SQLite, search, latest order, flags, reply templates
│   └── cli.py              # display only: search / tickets / flags commands
├── pytest.ini              # pythonpath = . so tests can import root modules
└── tests/
    ├── test_baseline.py    # call_llm with a fake Groq client; no key, no network
    ├── test_cost.py        # cost math, cached tokens, invalid usage, per-row model
    ├── test_runner.py      # pacing, retries, error rows, saving; real SDK over a mocked transport
    ├── test_dataset.py     # kb/ and eval/ structure: given entries exact, 15 questions, aligned expected rows
    ├── test_brewbuddy.py   # skip rule, BM25, safety entry, routing, rows; call_llm faked
    ├── test_compare.py     # averages, skip/error handling, cost, blind sheet and scores
    └── test_support_tool.py
```

Part B scripts live at the root because `baseline.py` uses root-relative paths (`kb/*`, `eval/questions.txt`). **Run every command from the repo root.**

## 5. Commands (fill in exact commands once they work; never list an untested command)

Tested (Windows, Python 3.13):
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # then add GROQ_API_KEY
```
Windows: if `venv`/`pip` fails with "No such file or directory" deep inside `site-packages`, the repo path is too long (260-char limit). Move the repo to a shorter path or enable long paths.

Tested (run 2026-12-12; each eval run took about 4 minutes):
```
pytest -q                         # no key, no network
python baseline.py                # → results_baseline.json  (15 API calls, paced 15 s)
python brewbuddy.py               # → results_mine.json      (≤15 API calls, same pacing)
python brewbuddy.py --no-routing  # → results_mine_noroute.json (ablation: all gpt-oss-120b)
python brewbuddy.py --out results_mine_v2.json   # → v2 settings into a new file
python compare.py                 # prints the README tables
python compare.py --make-sheet    # scoring sheet for versions not on a sheet yet; never rewrites a round
```

Part C, tested 2026-12-12 (run as modules so `support_tool` imports work):
```
python -m support_tool.generate_data            # → support_tool/data/orders.csv + tickets.csv
python -m support_tool.cli search 9876500011    # phone, order ID or AWB
python -m support_tool.cli tickets              # edit prompts; --no-edit just lists
python -m support_tool.cli flags
```

## 6. Part B rules

- **`baseline.py` stays as the starter code.** Only `call_llm` (and the imports it needs) may change. Copy carefully: the PDF lost indentation. `SYSTEM_PROMPT`, `load_kb()` and the whole-KB-every-time behaviour are untouched; a test asserts the prompt sent is `SYSTEM_PROMPT.format(kb=load_kb())`.
- **Approved exceptions to the starter code** (all user-approved on 2026-12-12; the README must list each one and why):
  1. **UTF-8 results file.** Results are written with `encoding="utf-8"`. Without it, Windows (cp1252) crashes on `₹` after all API calls are spent. Test: `test_main_writes_rupee_symbol`.
  2. **`LLMReply`.** `call_llm` returns a tuple that is still exactly `(text, input_tokens, output_tokens)` and also carries `.cached_input_tokens` and `.model` from the same response. There is no shared state, and `__getnewargs__` makes copy, deepcopy and pickle work. Tests: `test_llmreply_*`, `test_cached_*`, `test_model_comes_from_the_response_not_the_request`.
  3. **Extra row fields.** `answer()` adds `model` (the id Groq returned), `cached_input_tokens` and `total_latency_s`.
  4. **No SDK retries.** The client is built with `max_retries=0`, because SDK retry waits would land inside `latency_s`. `runner.py` retries instead. Tests: `test_client_built_once_with_key_from_env_and_no_sdk_retries`, `test_real_sdk_429_surfaces_once_and_runner_retries_outside_timer`.
  5. **`__main__` uses `runner.run_eval`**, shared with `brewbuddy.py` so both runs are identical. It loads questions with the starter's own expression, paces, retries, records errors, saves after every question, and refuses to overwrite an existing results file. Tests: `tests/test_runner.py`, `test_main_*`.
  6. **Optional `model` argument.** `call_llm(system, user, model=None)`; `None` means `MODEL`, so the baseline's own calls are unchanged. Only `brewbuddy.py` passes it, for routing (user-approved 2026-12-12). Tests: `test_model_override_is_sent_to_groq`, `test_answer_never_overrides_the_model`.
- **KB files:** one entry per file, same `id / topic / text` shape as the given entries. kb-001…kb-005 text is copied exactly. New KB facts (prices, offers, policies) come from the user; the AI may draft, the user approves.
- **KB provenance:**
  - kb-001…kb-005 are supplied by the assignment PDF.
  - **kb-006…kb-019 are synthetic assignment data** for the made-up brand "Daily Brew": drafted by the AI, approved by the user on 2026-12-12. They are **not independently verified company policies**. Their prices come from the assignment's own data (Part A: ₹540 / MRP ₹600; Part C: ₹399, ₹249).
  - The KB and eval set were frozen in the first commit. Changing either needs the user's approval and a README note.
  - This note lives here, in the README and in `eval/expected.md`, never inside `kb/`, because `load_kb()` pastes every file in `kb/` into the prompt.
- **Order-status skip:** match questions about a *specific* order's status ("my order hasn't arrived", "where is my order", order number, tracking). General questions such as "how long does delivery take?" must **not** be skipped; they go to retrieval (kb-004).
- **Routing:** health keywords (pregnancy, heart, blood pressure, medicine, …) or complaint words (`!!`, worst, money back, …) → `gpt-oss-120b`; everything else → `gpt-oss-20b`. Whole-word matches only ("liver" once matched inside "delivery").
- **Retrieval:** BM25. v1 used the top 3 entries, best match first. v2 (user-approved 2026-12-12, after blind scoring showed Q12 missing kb-007 at rank 4 and Q7 mixing up entry order) uses the top 4 (`TOP_K`), listed in the prompt in KB-file order (`PROMPT_IN_KB_ORDER`), as the baseline does. `retrieved_ids` stays best match first. Earlier results files are never rerun or overwritten; v2 goes to `results_mine_v2.json`, and the README says this change came after scoring. Medical questions must retrieve kb-003 (health-safety). Hinglish questions are a known weak spot for keyword search; handle it with a small, documented synonym map or a fallback, and report misses honestly.
- **Prompt:** keep the baseline's system prompt wording; only the KB block shrinks to the retrieved entries.
- **Determinism:** `temperature=0` on every call.
- **Result rows, identical in both files:** `question, answer, model, input_tokens, cached_input_tokens, output_tokens, latency_s, total_latency_s, attempts, error`. `results_mine.json`, `results_mine_noroute.json` and `results_mine_v2.json` add only `route` (`"skip"` or `"llm"`) and `retrieved_ids`. `brewbuddy.py` builds its rows from the same `LLMReply` and runs through the same `runner.run_eval`.
- **Skipped question (mine):** `call_llm` is never called. `model` is null, `input_tokens = cached_input_tokens = output_tokens = 0`, `latency_s = 0.0` (no LLM call), and `total_latency_s` is the real time taken. `compare.py` prices a skipped row at $0 without needing a model. Test: `test_skipped_question_never_calls_the_llm_and_records_zero`.
- **Cached-token flow:** Groq `usage.prompt_tokens_details.cached_tokens` → `LLMReply.cached_input_tokens` → row `cached_input_tokens` → `cost.row_cost_usd(row)`, priced by the row's own `model`. A null `prompt_tokens_details` is recorded as 0, meaning "no cache hit reported", and no discount is applied. A row missing the field or the model is an error, never assumed.
- **Latency, two numbers per row, same definitions in both versions:**
  - `latency_s`: the LLM call only (the starter's definition).
  - `total_latency_s`: the whole `answer()`. For the baseline that includes `load_kb()`; for mine, retrieval or the skip check.
  - Neither includes rate-limit pacing or retry waits: those happen in `runner.py`, between `answer()` calls. With a retry, both numbers cover only the successful attempt; `attempts` shows the retry.
  - The README explains the two numbers and reports `latency_s` averaged over LLM calls only, plus `total_latency_s` averaged over all answered questions.
- **Pacing:** `runner.PACING_S = 15` between questions (about 4 calls/min). 15 questions take about 4 minutes. Account limits verified 2026-12-12 from response headers, same for both models: 1,000 requests/day, 8,000 tokens/min (Free plan values).
- **Retries:** at most 2 (3 attempts), only on 429, 5xx and connection errors. The wait is `retry-after` if Groq sends it, otherwise 30 s. Other API errors (400/401/404) are not retried.

### Measurement honesty (non-negotiable)

- Token counts come **only** from the provider's `usage` fields. Never estimate them with a tokenizer and present them as measured.
- `output_tokens` includes the model's hidden reasoning tokens (billed). Don't subtract them. Say in the README that they are included, because they make output counts and latency vary between runs.
- Per-call cost = `((input − cached) × input_price + cached × cached_price + output × output_price) / 1,000,000` (`cost.cost_usd`). Cost per 1,000 questions = 1000 × mean per-call cost × `USD_INR`. Prices and the exchange rate live only in `cost.py`, each with its source URL and the date it was verified. Never change them without re-verifying. The free tier costs ₹0 in practice; the table uses list prices, and the README says so.
- Groq caches repeated prompt prefixes automatically for this model (it can't be turned off), so the baseline's identical whole-KB prompt may be billed partly at the cached price. Cached counts come only from `usage.prompt_tokens_details.cached_tokens`. If they aren't reported, all input is billed at the full price. Never assume a cache hit.
- Skipped questions count as 0 tokens in "Mine" averages. Also report averages over LLM calls only, so the saving is not overstated.
- A failed request (retries used up, or a non-retryable error) becomes an error row: `answer`, `model`, all token fields and both latencies are null, and `error` holds the reason. It is excluded from token, cost and latency averages, its count is reported, and it is **never scored as a good answer**. `cost.row_cost_usd` raises on it rather than pricing it. Never record a failure as 0 tokens.
- Run each version once. A results file is never overwritten (`run_eval` refuses). Record each run's start time in the README, because Groq's 2-hour prompt cache depends on what ran before.
- **"Good answers" are scored by the user by hand** in `eval/scores.csv`. The AI never fills or edits scores. Blind: `python compare.py --make-sheet` writes `eval/scoring_sheet.md` (answers shuffled per question, version hidden) and an empty `eval/scores.csv`; `compare.py` maps scores back through `eval/scoring_key.json`, and a version shows "pending" until all its answers are scored. Versions added after round 1 go to a round-2 sheet (`*_round2.*`); a single-version sheet is not blind across versions, and it says so.
- 15 questions is a small sample: a 1-answer difference is noise. The README says so.
- `eval/questions.txt` and `eval/expected.md` are frozen after their first commit, before `brewbuddy.py` exists. Any later change needs the user's approval and a note in the README. This prevents tuning retrieval to the test.

## 7. Part C rules

- Given schema plus one added column: `shipped_at` (ISO 8601, empty for `packed`). The generator also fills `shipped_at` for the 4 given rows; the README states this.
- **"Today" is a fixed `REFERENCE_DATE` constant** in `store.py`: 2026-11-27 00:00, the day after the last sample ticket (proposed by the AI, to be confirmed by the user; stated in the README), so flags are reproducible. Never use the system clock for flags.
- Overdue flag: `status == "shipped"` and `REFERENCE_DATE − shipped_at > 7 days`.
- Generated data must be internally consistent:
  - Unit prices from the given rows: Cold Brew 6-pack ₹540, Beans 250g ₹399, Instant Coffee ₹249; `total` = sum of qty × price
  - `packed` rows have empty courier, AWB and `shipped_at`
  - AWB prefix matches courier (Delhivery → `DL`, BlueDart → `BD`, others defined once in the generator)
  - `created_at ≤ shipped_at`; statuses plausible for their dates
  - Repeat customers exist (one phone, many orders)
  - Fixed random seed; the 4 given orders and 2 given tickets kept exactly
  - Tickets grown too, so the "> 1 open ticket" flag has cases to show
- Search: phone numbers normalised to the last 10 digits; order ID and AWB matched case-insensitively. An order ID or AWB resolves to its customer, then all of that customer's orders are shown, newest first.
- Suggested replies: one template per status. They must handle the case where the ticket text conflicts with the status (e.g. T502 "never got my coffee" while DB10234 is `returned`).
- "Send" does not send anything. It copies the edited text and/or marks the reply as drafted. Say so in the UI and README.
- `cli.py` only parses arguments and prints; all logic lives in `store.py`, so it can be tested without the CLI. The edit prompt takes an `ask` function, so tests can drive it.

## 8. Coding conventions

- PEP 8, 4-space indents, `snake_case`. Plain functions first; add a class only when state demands it.
- Standard library first. No new dependency for something a few lines can do.
- Open every file with `encoding="utf-8"` (Hinglish text, ₹ symbol). Write JSON with `ensure_ascii=False`.
- No hard-coded absolute paths; everything is relative to the repo root.
- Constants (model name, top-k, `REFERENCE_DATE`, prices) are defined once, near the top of the file that uses them.
- Comments explain *why*, not *what*. Mark a known shortcut as `# shortcut: <limit>, <when to upgrade>`.
- Keep functions small enough to explain in a live code walkthrough.

## 9. Error handling

- Missing `GROQ_API_KEY` → stop at startup with a clear message naming `.env.example`. No stack trace for config errors.
- `call_llm` never retries (`max_retries=0`) and raises on any API error. `runner.run_eval` handles errors for both versions: it retries 429, 5xx and connection errors (see §6), turns a final failure into an error row and continues, and lets any other exception stop the run. Rows are saved after every question with a write-then-rename, so rows already saved survive a crash.
- No bare `except:` and no `except Exception: pass`. Catch specific errors, and log or record them.
- CSV loading: check the required columns exist; report a bad row with its line number and the reason. Never drop rows silently.
- CLI: empty or unknown search input → a friendly "no results" message. Missing data files → a message naming `python -m support_tool.generate_data`, no stack trace.
- Never let an error turn into a fake success: a failed LLM call is never shown as an answer, and a failed load is never shown as "0 orders".

## 10. Testing

- Run `pytest -q` after every change to tested code, and report the result. **No test calls the real LLM API.** Eval runs are separate, cost tokens, and run only when the user asks.
- `tests/test_brewbuddy.py`:
  - order-skip detector: positive cases ("my order hasn't arrived", "where is order DB10231") and negative cases ("how long does delivery take?")
  - BM25 ranks the obviously relevant entry first for a few hand-picked queries; medical queries retrieve kb-003
  - `call_llm` is mocked, so the pipeline is tested without network access
- `tests/test_support_tool.py` (on the 4 given orders + 2 given tickets):
  - search by 9876500011 → DB10233 then DB10231 (newest first); search by `bd772110` finds Rohit's order
  - T501 → latest order DB10233 (`packed`); T502 → DB10234 (`returned`)
  - overdue flag is correct for a fixed `REFERENCE_DATE` on both sides of the 7-day boundary
  - a customer with 2 open tickets is flagged
  - phone normalisation (`+91 98765 00011` → `9876500011`)
- Generator sanity test: ~1,000 rows, unique order IDs, totals match prices, `packed` rows have no AWB, `created_at ≤ shipped_at`, given rows unchanged.
- A feature is "working" only after its test passes **or** it has been run and its output checked. Say which.

## 11. Security

- No secrets in code, logs, commits or `ai-logs/`. Before committing `ai-logs/`, search the transcripts for keys and personal details (e.g. email addresses) and redact them.
- `.env` is gitignored; only `.env.example` with empty placeholders is committed.
- SQL uses parameterised queries only (`?` placeholders). Never build SQL with f-strings or `+`.
- Ticket text is untrusted input: it is only printed, never executed or put into SQL text. (If a web UI is ever added: Jinja autoescaping on, no `|safe`, Flask on `127.0.0.1` with `debug=False`.)
- All customer data is synthetic. The generator never uses real names or phone numbers beyond the given sample pattern.
- The customer's question goes in the user message, never into the system-prompt template.

## 12. API keys and environment variables

| Variable | Required | Purpose |
|---|---|---|
| `GROQ_API_KEY` | yes (Part B) | Groq API access |
| `GROQ_MODEL` | no (default `openai/gpt-oss-120b`) | Model for baseline and mine |

- Loaded via `python-dotenv` in `baseline.py` (and reused by `brewbuddy.py`).
- `.env.example` lists every variable with an empty value and a one-line comment.
- The AI never asks for, prints, echoes or writes a real key. The user puts it in `.env` themselves.
- Part C needs no keys.

## 13. Maintaining documentation

- **README.md**
  - The results table is generated from `results_*.json` + `eval/scores.csv` by `compare.py`. Never typed by hand, never edited to look better.
  - Must state: that kb-006…kb-019 are synthetic assignment data (not verified company policies), model, prices with source and date, USD→INR rate used, the cost formula, the free-tier note, the latency caveat, the sample-size caveat, the skipped-question handling, `REFERENCE_DATE`, the added `shipped_at` column, the 1-lakh answer, and "next week" plans.
  - "How to run" is retested from a fresh clone before submission (target: under 5 minutes).
- **AI_NOTES.md** — a running log, kept up to date throughout the assignment:
  - **AI mistakes:** add an entry as soon as a genuine AI mistake is found, whether the user or the AI found it. Each entry covers: what the AI suggested or implemented; why it was wrong or incomplete; how it was detected (test, docs, real API call, review); the correction; and what the user learned.
  - **Decisions against the AI:** add an entry whenever the user overrides an AI suggestion: what the AI suggested, what the user decided, and why.
  - **Never manufacture entries** to reach the required 3. Bugs in the given starter code and environment problems are not AI mistakes.
  - The AI writes the factual parts. "What I learned" and "Why" lines are marked _(draft)_ for the user to confirm or rewrite; the AI never presents them as the user's final words.
  - Mention every new entry in the end-of-task report.
- **CLAUDE.md** — update §4 and §5 in the same change that adds, moves or renames files or commands.
- **ai-logs/** — export the transcript at the end of every working session (redacted, see §11).

## 14. AI collaboration rules

1. **Inspect before modifying.** Read the file and its callers/tests before changing it.
2. **Never rewrite working code without a reason.** State the reason before doing it.
3. **Small, focused changes.** One concern per change; no drive-by refactors.
4. **Never invent data, measurements or test results.** No made-up token counts, latencies, scores, prices or "it works". If something was not run, say "not run".
5. **Explain significant decisions** (a new file, an algorithm choice, a deviation from this document) in one or two lines, and note them for the README.
6. **Run relevant tests after changes** (`pytest -q`) and report the actual output.
7. **Report at the end of every task:** files changed, tests run with their result, and remaining limitations or anything not verified.
8. **Never claim a feature works without verification.** A test, or a run with its output checked.
9. **Ask the user before:** adding dependencies; changing architecture or this stack; editing frozen eval files; changing kb-001…kb-005; changing `baseline.py` beyond `call_llm`; running API-cost eval runs; any git push.
10. **Never:** fill in `eval/scores.csv`; manufacture `AI_NOTES.md` entries or present draft learnings as the user's own words; commit `.env` or keys; build features outside §1.
11. **Log your own mistakes.** When a genuine AI mistake is found (by a test, a real API call, docs or review), add it to `AI_NOTES.md` in the same task (§13), even if the AI found it itself.
12. Prefer the simplest approach that meets the requirement; the user must be able to explain and extend every line live.
