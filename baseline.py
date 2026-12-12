# baseline.py: the naive version. Sends the WHOLE knowledge base every time.
import glob, time, json
import os
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
MODEL = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
_client = None

def load_kb():
    text = ""
    for path in sorted(glob.glob("kb/*")):
        text += open(path, encoding="utf-8").read() + "\n"
    return text

SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew coffee.
Answer ONLY using the knowledge base below. If the answer is not in it, say you
are not sure and offer to connect the customer to the support team.
Never give medical advice.

KNOWLEDGE BASE:
{kb}
"""

class LLMReply(tuple):
    """Exactly (answer_text, input_tokens, output_tokens), as the starter code requires,
    plus .cached_input_tokens and .model read from the same response (no shared state)."""
    def __new__(cls, text, tok_in, tok_out, cached_input_tokens, model):
        reply = super().__new__(cls, (text, tok_in, tok_out))
        reply.cached_input_tokens = cached_input_tokens
        reply.model = model
        return reply

    def __getnewargs__(self):  # lets copy, deepcopy and pickle rebuild it
        return (*self, self.cached_input_tokens, self.model)

def call_llm(system, user, model=None):
    """Plug in your provider here (Claude, OpenAI, Gemini, Groq...).
    Must return: (answer_text, input_tokens, output_tokens).
    Most provider responses include token usage; use those numbers.
    model: optional override for brewbuddy.py's routing; the baseline never passes it."""
    global _client
    if _client is None:  # created lazily so tests can import this module without a key
        key = os.getenv("GROQ_API_KEY")
        if not key:
            raise SystemExit("GROQ_API_KEY is not set. Copy .env.example to .env and add your key.")
        # no SDK retries: their waits would land inside the latency timer; runner.py retries instead
        _client = Groq(api_key=key, max_retries=0)
    resp = _client.chat.completions.create(
        model=model or MODEL,
        temperature=0,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": user}],
    )
    details = resp.usage.prompt_tokens_details
    # null details = Groq reported no cache hit: record 0, so no cache discount is applied
    cached = details.cached_tokens if details is not None else 0
    return LLMReply(resp.choices[0].message.content, resp.usage.prompt_tokens,
                    resp.usage.completion_tokens, cached, resp.model)

def answer(question):
    t0 = time.time()  # total_latency_s: the whole question, load_kb included
    kb = load_kb()
    start = time.time()
    reply = call_llm(SYSTEM_PROMPT.format(kb=kb), question)
    text, tok_in, tok_out = reply
    return {"question": question, "answer": text, "model": reply.model,
            "input_tokens": tok_in, "cached_input_tokens": reply.cached_input_tokens,
            "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2),
            "total_latency_s": round(time.time() - t0, 2)}

if __name__ == "__main__":
    from runner import run_eval  # same question loading, pacing, retries and saving as brewbuddy.py
    results = run_eval(answer, "results_baseline.json")
    print("done:", len(results), "questions")
