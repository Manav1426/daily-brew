"""brewbuddy.py: the cheaper Brew Buddy. Same prompt template and call_llm as baseline.py, but:

1. Order-status questions get a fixed hand-over reply, with no LLM call (kb-004 says to hand them over).
2. Only the 3 most relevant KB entries (BM25 keyword search) go into the prompt, not the whole KB.
3. Routine questions go to a smaller, cheaper model; health and complaint questions go to the big one.

    python brewbuddy.py               -> results_mine.json
    python brewbuddy.py --no-routing  -> results_mine_noroute.json (steps 1+2 only, everything on the big model)
    python brewbuddy.py --out FILE    -> FILE instead (results files are never overwritten)

Version history (which settings produced which results file):
    v1: TOP_K = 3, entries in the prompt best match first  -> results_mine.json, results_mine_noroute.json
    v2: TOP_K = 4, entries in the prompt in KB-file order  -> results_mine_v2.json
"""
import functools
import glob
import math
import re
import sys
import time
from collections import Counter

from baseline import MODEL as BIG_MODEL, SYSTEM_PROMPT, call_llm

SMALL_MODEL = "openai/gpt-oss-20b"
# v2 (after blind scoring of v1): 4 entries, because the ingredients entry ranked 4th for Q12.
TOP_K = 4
# v2: list retrieved entries in KB-file order, as the baseline's load_kb() does. In v1 (best match first)
# the unopened shelf-life entry came before the after-opening one for Q7, and the answer mixed them up.
PROMPT_IN_KB_ORDER = True
SAFETY_ID = "kb-003"   # health-safety policy: always in the prompt for health questions
K1, B = 1.5, 0.75      # standard BM25 settings

HANDOFF_REPLY = ("I'm really sorry about the trouble with your order, and I understand how frustrating "
                 "this is. I can't see order details myself, so I'm passing this to our support team, "
                 "who will check it for you. Please share your order number, and they'll get back to you "
                 "within 24 hours (Monday to Saturday, 9 am to 7 pm IST).")

# Questions about one specific order's status. General questions ("how long does delivery take?",
# "my order arrived damaged", "can I cancel my order?") must NOT match: the KB answers them.
ORDER_STATUS = re.compile(r"""
    \bwhere(?:\s+is|['’]s)\s+(?:my|our|the)\s+(?:order|parcel|package|shipment|delivery)\b
  | \bwhen\s+will\s+(?:my|our|the)\s+(?:order|parcel|package|shipment)\b
  | \b(?:order|delivery|shipping)\s+status\b | \bstatus\s+of\s+(?:my|our|the)\s+order\b
  | \btrack(?:ing)?\s+(?:my|our|the)\s+(?:order|parcel|package|shipment)\b
  | \bDB\d{4,}\b
  | \b(?:hasn['’]?t|has\s+not|haven['’]?t|have\s+not|not\s+yet|still\s+not|never)\s+(?:been\s+)?
       (?:arrived|come|reached|received|delivered|got|gotten)\b
  | \b(?:didn['’]?t|did\s+not)\s+(?:arrive|come|reach|get)\b
  | \b(?:order|parcel)\b.*\b(?:kab|kidhar|kahan)\b | \bkab\s+(?:aayega|ayega|aayegi|milega|pahunchega)\b
  | \b(?:nahi|nahin)\s+(?:aaya|aayi|mila|mili|pahuncha)\b
""", re.I | re.X)

# Word boundaries matter: without them "liver" matched inside "delivery".
HEALTH = re.compile(r"\b(?:pregnan\w*|heart|blood\s+pressure|bp|medicines?|medications?|tablets?|doctors?|"
                    r"diabet\w*|allerg\w*|health\w*|kidneys?|liver|anxiety|sleep\w*|breastfeed\w*)\b", re.I)
COMPLAINT = re.compile(r"!{2,}|\b(?:worst|ridiculous|terrible|awful|angry|unacceptable|complain\w*|"
                       r"money\s+back|cheat\w*|fraud|scam)\b", re.I)

STOPWORDS = set("""a an the is it its to of in on for and or do does did i my me we you your how what
    which when where can could should would will with at be this that are was from after before any
    about much many there have has please our us hai hota hoti ka ki ke ko mein me se kya aur ek""".split())
# Common Hinglish words -> the English word the KB uses. Kept small and general (not tuned to the test set).
HINGLISH = {"din": "days", "chalega": "last", "chalta": "last", "kaise": "how", "banaye": "make",
            "banana": "make", "banau": "make", "rakhe": "store", "rakhna": "store", "thanda": "cold",
            "garam": "hot", "doodh": "milk", "cheeni": "sugar", "daam": "price", "keemat": "price",
            "kholne": "opening", "khula": "opened", "pahunchega": "arrive"}


def stem(word):
    """Very small suffix stripper, so "arrived"/"arrives" and "bottle"/"bottles" match.
    # shortcut: not a real stemmer (Porter/Snowball); upgrade if misses show up in a bigger eval."""
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and not word.endswith("ss") and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def tokenize(text):
    words = []
    for w in re.findall(r"[a-z0-9₹%]+", text.lower()):
        for w in HINGLISH.get(w, w).split():
            if w in STOPWORDS:
                continue
            words.append(stem(w))
    return words


@functools.lru_cache(maxsize=1)
def load_index(kb_dir="kb"):
    """Read every KB entry once: [(id, raw_file_text, tokens)], document frequencies, avg length."""
    entries = []
    for path in sorted(glob.glob(f"{kb_dir}/*")):
        raw = open(path, encoding="utf-8").read()
        m = re.match(r"- id: (\S+)\n  topic: (\S+)\n  text: (.+)", raw)
        if not m:
            raise ValueError(f"{path} is not a KB entry (expected id / topic / text)")
        entries.append((m[1], raw, tokenize(f"{m[2]} {m[3]}")))
    df = Counter(t for _, _, toks in entries for t in set(toks))
    avgdl = sum(len(toks) for _, _, toks in entries) / len(entries)
    return entries, df, avgdl


def retrieve(question, k=TOP_K):
    """Top-k KB entries by BM25 score, as [(id, raw_file_text)]. Entries scoring 0 are never returned."""
    entries, df, avgdl = load_index()
    n, terms = len(entries), set(tokenize(question))
    scored = []
    for kb_id, raw, toks in entries:
        tf = Counter(toks)
        score = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    * tf[t] * (K1 + 1) / (tf[t] + K1 * (1 - B + B * len(toks) / avgdl))
                    for t in terms if t in tf)
        if score > 0:
            scored.append((score, kb_id, raw))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [(kb_id, raw) for _, kb_id, raw in scored[:k]]


def select_entries(question):
    hits = retrieve(question)
    if HEALTH.search(question) and SAFETY_ID not in [kb_id for kb_id, _ in hits]:
        safety = next((kb_id, raw) for kb_id, raw, _ in load_index()[0] if kb_id == SAFETY_ID)
        hits = [safety] + hits[:TOP_K - 1]
    return hits


def pick_model(question, routing=True):
    if not routing or HEALTH.search(question) or COMPLAINT.search(question):
        return BIG_MODEL
    return SMALL_MODEL


def answer(question, routing=True):
    t0 = time.time()
    if ORDER_STATUS.search(question):
        return {"question": question, "answer": HANDOFF_REPLY, "model": None,
                "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0,
                "latency_s": 0.0, "total_latency_s": round(time.time() - t0, 2),
                "route": "skip", "retrieved_ids": []}
    hits = select_entries(question)  # best match first; recorded in this order in retrieved_ids
    model = pick_model(question, routing)
    in_prompt = sorted(hits) if PROMPT_IN_KB_ORDER else hits
    kb = "".join(raw + "\n" for _, raw in in_prompt)  # same layout as baseline.load_kb(), fewer entries
    start = time.time()
    reply = call_llm(SYSTEM_PROMPT.format(kb=kb), question, model=model)
    text, tok_in, tok_out = reply
    return {"question": question, "answer": text, "model": reply.model,
            "input_tokens": tok_in, "cached_input_tokens": reply.cached_input_tokens,
            "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2),
            "total_latency_s": round(time.time() - t0, 2),
            "route": "llm", "retrieved_ids": [kb_id for kb_id, _ in hits]}


if __name__ == "__main__":
    from runner import run_eval  # same question loading, pacing, retries and saving as baseline.py
    args = sys.argv[1:]
    routing = "--no-routing" not in args
    out = "results_mine.json" if routing else "results_mine_noroute.json"
    if "--out" in args:
        out = args[args.index("--out") + 1]
    results = run_eval(functools.partial(answer, routing=routing), out)
    print("done:", len(results), "questions")
