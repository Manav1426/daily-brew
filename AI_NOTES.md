# AI_NOTES

A running log of where the AI (Claude Code) got something wrong or sub-optimal, and of decisions I made against its suggestions. Entries are added when they happen, not afterwards.

Rules for this log:
- Only genuine mistakes: something the AI suggested or implemented that was wrong or incomplete. Bugs in the given starter code and problems with my machine are not AI mistakes.
- Each entry says how the mistake was detected, including when the AI found it itself during a review I asked for.
- The AI drafts the factual parts from the session. **"What I learned" and "Why" lines marked _(draft)_ are mine to confirm or rewrite.**

For the submission, I'll pick 3 mistakes and 1 decision from the lists below.

---

## AI mistakes

### 1. Default model chosen from memory had been retired (2026-12-12)
- **What the AI did:** made `llama-3.3-70b-versatile` the default model in `CLAUDE.md`, `baseline.py` and `.env.example`, from its own knowledge, without checking that Groq still served it. (It had flagged this as a risk to check, but still coded it in as the default.)
- **Why it was wrong:** the model no longer exists for this account. Every Part B run would have failed.
- **How it was detected:** the first real API call returned `404 model_not_found`. The key was valid (a 401 would have meant a bad key), and only the model id was wrong.
- **Correction:** listed the models the key can use with a free `models.list()` call, compared `openai/gpt-oss-120b` and `qwen/qwen3.8-27b` with one tiny prompt each, and I chose `openai/gpt-oss-120b`. The default and docs were updated, and CLAUDE.md records that the old model was retired.
- **What I learned:** _(draft)_ Model ids and prices change quickly. Check them against the live API or docs before writing them into code, rather than trusting what the AI remembers.

### 2. Groq's automatic prompt caching was overlooked, so baseline cost would have been overstated (2026-12-12)
- **What the AI did:** the plan and `CLAUDE.md` treated caching only as an app-level technique we could choose ("caching would show no honest saving"). `call_llm` returned only `(text, input_tokens, output_tokens)`, and `answer()` kept only those, so any cache information was thrown away.
- **Why it was wrong:** Groq caches repeated prompt prefixes **automatically** for `gpt-oss-120b`, and it can't be turned off. Cached input costs $0.17/M instead of $0.33/M. The baseline sends the same whole-KB prompt every time, so its later calls are likely to be partly cached. Pricing every input token at full price would overstate the baseline's cost and exaggerate my version's savings.
- **How it was detected:** while verifying the official pricing (a step I asked for), the AI read Groq's prompt-caching docs and the `prompt_tokens_details.cached_tokens` field in the SDK types.
- **Correction:**
  - `call_llm` returns `LLMReply`, still exactly `(text, in, out)`, with `.cached_input_tokens` from the same response.
  - Every result row stores `cached_input_tokens`.
  - `cost.py` bills the cached part at the cached price.
  - Null cache details are recorded as 0 observed, with no discount, and never assumed.
  - Tests use the real recorded usage and Groq's documented cache-hit example.
- **What I learned:** _(draft)_ Provider-side behaviour such as caching and hidden reasoning tokens changes what "cost" means. Read the provider's billing docs before trusting a token × price formula.

### 3. SDK retries put rate-limit waits inside the latency timer (2026-12-12)
- **What the AI did:** during setup it relied on the Groq SDK's built-in retries (2 retries with backoff by default), and CLAUDE.md said "don't add a second retry loop". The baseline's `__main__` also had no error handling.
- **Why it was wrong:**
  - The SDK retries inside `call_llm`, which sits inside `answer()`'s latency timer.
  - The Free plan allows 8K tokens/min, and the baseline sends the biggest prompts, so it would hit 429s and wait the most. That would inflate its latency and make my version look faster for the wrong reason.
  - One failure after the retries would have crashed the run and lost every result, after the API calls were already spent.
- **How it was detected:** in the pre-evaluation consistency review I asked for ("confirm latency measurement is consistent"), the AI checked Groq's published rate limits and traced where retry waits happen.
- **Correction:**
  - The client now uses `max_retries=0`.
  - A shared `runner.py` paces both versions 15 s apart and retries 429, 5xx and connection errors *between* `answer()` calls, so outside both timers.
  - A failure becomes an error row that is never scored as an answer.
  - Results are saved after every question.
  - A test with the real SDK over a mocked HTTP layer shows a 429 makes exactly 2 requests, with the wait outside the timer.
- **What I learned:** _(draft)_ Library defaults like automatic retries can quietly change what a measurement means. Check where the waiting happens relative to the timer.

### 4. `LLMReply` broke `copy`, `deepcopy` and `pickle` (2026-12-12)
- **What the AI did:** created `LLMReply`, a tuple subclass whose `__new__` needs 4 (later 5) arguments, without telling Python how to rebuild it.
- **Why it was wrong:** `copy.copy`, `copy.deepcopy` and `pickle` all raised `TypeError`. Nothing used them yet, so this was latent, but it would have broken any later code that copied results or used multiprocessing.
- **How it was detected:** I asked for a compatibility check, and the AI ran explicit copy, deepcopy and pickle probes on Python 3.13.
- **Correction:** added `__getnewargs__`, with tests for copy, deepcopy and pickle protocols 2–5 alongside the existing tuple behaviour.
- **What I learned:** _(draft)_ A "clever" small class still needs its edge cases tested before relying on it.

### 5. "Never default the model" also rejected skipped questions (2026-12-12)
- **What the AI did:** to meet my rule that cost must use each row's recorded model and never a default, it made `row_cost_usd` reject every row without a model.
- **Why it was incomplete:** an order-status question that is skipped makes no LLM call, so its row has no model. The documented contract says such a row costs $0, but the code would have raised an error on it.
- **How it was detected:** the AI found the contradiction itself, while updating CLAUDE.md to describe the skipped-row contract, before reporting the change. Docs and code were checked against each other by hand.
- **Correction:** a row with no model and exactly zero tokens costs $0. A missing model with any tokens, and error rows with null counts, still raise. All three cases have tests.
- **What I learned:** _(draft)_ A strict rule needs to be checked against every kind of row it will see, including the "nothing happened" case.

---

## Decisions I made against the AI's suggestion

### A. No global state for cached-token data
- **AI suggested:** keep `call_llm`'s 3-value return and store the raw usage in a module-level variable that `answer()` reads afterwards.
- **I decided:** no unnecessary global state. The cached count must stay attached to the exact API call it came from.
- **Result:** `LLMReply`, a tuple that still unpacks to `(text, in, out)` and carries that call's own cached count. A test confirms two calls keep separate values.
- **Why:** _(draft)_ A shared variable can hold a stale value from a previous or failed call, and it can't be trusted if calls ever overlap. Keeping the data on the return value makes that mix-up impossible.

### B. The same two latency measurements for both versions
- **AI suggested:** keep the time spans as they were (the baseline's timer excluded `load_kb()`, mine would include retrieval) and add an LLM-only average, arguing the difference was tiny and only hurt my version.
- **I decided:** record **both** `latency_s` (LLM call only) and `total_latency_s` (whole question) in both versions, with rate-limit waits outside both, and explain the difference in the README.
- **Why:** _(draft)_ A comparison is only fair if both sides are measured the same way. "The bias only hurts me" is still bias, and two clearly defined numbers are easier to defend.

### C. Verify the account's real rate limits instead of assuming the Free plan
- **AI suggested:** use the Free plan limits from Groq's public docs, with a pause of about 12 s between calls.
- **I decided:** verify the limits for this actual account before the first evaluation run (still pending), and start more conservatively at 15 s.
- **Why:** _(draft)_ The run's validity depends on not hitting limits mid-run. I'd rather measure my own account than assume, and the extra seconds cost nothing.
