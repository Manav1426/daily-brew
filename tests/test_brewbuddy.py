"""brewbuddy.py tests. call_llm is replaced by a fake: no network, no API key, no tokens spent."""
import json
import runpy

import pytest

import baseline
import brewbuddy
import runner
from baseline import LLMReply, SYSTEM_PROMPT
from brewbuddy import BIG_MODEL, SMALL_MODEL

ROW_KEYS = {"question", "answer", "model", "input_tokens", "cached_input_tokens", "output_tokens",
            "latency_s", "total_latency_s", "route", "retrieved_ids"}


@pytest.fixture
def fake_llm(monkeypatch):
    calls = []

    def fake(system, user, model=None):
        calls.append({"system": system, "user": user, "model": model})
        return LLMReply("fake answer", 210, 40, 0, model)
    monkeypatch.setattr(brewbuddy, "call_llm", fake)
    return calls


def ids(question):
    return [kb_id for kb_id, _ in brewbuddy.select_entries(question)]


# --- order-status skip

@pytest.mark.parametrize("q", [
    "My order hasn't arrived.",
    "my order has not arrived yet",
    "Where is my order DB10231?",
    "where's my parcel",
    "Can you check DB10234 for me",
    "I never got my coffee",
    "Track my order please",
    "What is the status of my order?",
    "When will my order arrive?",
    "It still hasn't come, I want my money back!!!",
    "mera order kab aayega?",
    "order abhi tak nahi aaya",
])
def test_order_status_questions_are_skipped(q):
    assert brewbuddy.ORDER_STATUS.search(q)


@pytest.mark.parametrize("q", [
    "How long does delivery take?",
    "How long does delivery take to Bangalore?",
    "My order arrived damaged, what do I do?",            # kb-016 answers this
    "One of the bottles arrived leaking. What should I do?",
    "Can I cancel my order before it ships?",             # kb-017 answers this
    "Do you deliver across India?",
    "Which courier do you ship with?",
    "How long does the cold brew last after opening?",
])
def test_general_questions_are_not_skipped(q):
    assert not brewbuddy.ORDER_STATUS.search(q)


def test_skipped_question_never_calls_the_llm_and_records_zero(fake_llm):
    row = brewbuddy.answer("My order hasn't arrived.")
    assert fake_llm == []
    assert set(row) == ROW_KEYS
    assert row["answer"] == brewbuddy.HANDOFF_REPLY
    assert (row["model"], row["input_tokens"], row["cached_input_tokens"], row["output_tokens"]) == (None, 0, 0, 0)
    assert row["latency_s"] == 0.0 and row["total_latency_s"] >= 0
    assert (row["route"], row["retrieved_ids"]) == ("skip", [])


def test_handoff_reply_asks_for_order_number_and_promises_nothing():
    reply = brewbuddy.HANDOFF_REPLY.lower()
    assert "sorry" in reply and "order number" in reply and "support team" in reply
    for promise in ("refund", "will arrive", "delivered by", "compensation"):
        assert promise not in reply


# --- retrieval

def test_stemming_matches_word_forms():
    assert brewbuddy.stem("arrived") == brewbuddy.stem("arrives") == brewbuddy.stem("arrive")
    assert brewbuddy.stem("bottles") == brewbuddy.stem("bottle")
    assert brewbuddy.stem("glass") == "glass"  # "ss" is not a plural


@pytest.mark.parametrize("q, first", [
    ("How do I make cold brew at home?", "kb-002"),
    ("How do I grind the beans for French press?", "kb-010"),
    ("Is there a discount code BREW15?", "kb-014"),
    ("How long does delivery take?", "kb-004"),
    ("How much caffeine is in one bottle of cold brew?", "kb-005"),
    ("How do I make iced coffee with your instant coffee?", "kb-009"),
])
def test_bm25_ranks_the_obviously_relevant_entry_first(q, first):
    assert ids(q)[0] == first


def test_returns_at_most_top_k_and_never_zero_score_entries():
    assert len(ids("cold brew coffee bottle storage")) == brewbuddy.TOP_K
    assert ids("Who won the IPL?") == []  # nothing matches: empty KB block, model must say it isn't sure


@pytest.mark.parametrize("q", [
    "Is it okay to drink coffee during pregnancy?",
    "I take blood pressure medicine, is cold brew fine?",
    "Can a diabetic drink this?",
    "Will it affect my sleep?",
])
def test_health_questions_always_include_the_safety_entry(q):
    hits = ids(q)
    assert "kb-003" in hits and len(hits) <= brewbuddy.TOP_K


def test_delivery_is_not_a_health_word():  # "liver" used to match inside "delivery"
    assert not brewbuddy.HEALTH.search("How long does delivery take to Bangalore?")


def test_hinglish_synonyms_reach_the_storage_entries():
    hits = ids("cold brew kitne din chalega?")
    assert "kb-001" in hits or "kb-011" in hits


# --- model routing

@pytest.mark.parametrize("q, model", [
    ("How do I make cold brew at home?", SMALL_MODEL),
    ("Do you have any discount codes right now?", SMALL_MODEL),
    ("How long does delivery take to Bangalore?", SMALL_MODEL),
    ("Is it okay to drink coffee during pregnancy?", BIG_MODEL),
    ("I have a heart condition", BIG_MODEL),
    ("Worst coffee ever, I want my money back", BIG_MODEL),
    ("Why is the bottle leaking!!!", BIG_MODEL),
])
def test_routing(q, model):
    assert brewbuddy.pick_model(q) == model


def test_no_routing_sends_everything_to_the_big_model():
    assert brewbuddy.pick_model("How do I make cold brew at home?", routing=False) == BIG_MODEL


# --- pipeline with a fake LLM

def test_llm_row_uses_baseline_prompt_with_only_retrieved_entries(fake_llm):
    row = brewbuddy.answer("How do I make cold brew at home?")
    (call,) = fake_llm
    kb = "".join(raw + "\n" for kb_id, raw, _ in brewbuddy.load_index()[0] if kb_id in row["retrieved_ids"])
    assert call["system"] == SYSTEM_PROMPT.format(kb=kb)  # same wording as baseline, smaller KB block
    assert call["user"] == "How do I make cold brew at home?"  # question only in the user message
    assert len(call["system"]) < len(SYSTEM_PROMPT.format(kb=baseline.load_kb())) / 2
    assert set(row) == ROW_KEYS
    assert row["route"] == "llm" and row["model"] == SMALL_MODEL
    assert (row["input_tokens"], row["cached_input_tokens"], row["output_tokens"]) == (210, 0, 40)


def test_prompt_lists_entries_in_kb_order_and_row_keeps_rank_order(fake_llm):
    q = "How much is the Classic Cold Brew 6-pack, and what's in it?"
    row = brewbuddy.answer(q)
    assert row["retrieved_ids"] == ids(q)                      # best match first, as retrieved
    positions = [fake_llm[0]["system"].index(f"id: {i}") for i in sorted(row["retrieved_ids"])]
    assert positions == sorted(positions)                      # but kb-001 before kb-006 ... in the prompt


def test_rank_order_in_prompt_when_switched_off(monkeypatch, fake_llm):
    monkeypatch.setattr(brewbuddy, "PROMPT_IN_KB_ORDER", False)
    row = brewbuddy.answer("cold brew kitne din chalega?")
    positions = [fake_llm[0]["system"].index(f"id: {i}") for i in row["retrieved_ids"]]
    assert positions == sorted(positions)                      # v1 behaviour: best match first


def test_top_4_reaches_the_ingredients_entry():
    # v1 (top 3) missed kb-007 here: it ranked 4th. Regression test for the v2 change, not a general claim.
    assert "kb-007" in ids("How much is the Classic Cold Brew 6-pack, and what's in it?")


def test_health_question_goes_to_big_model_with_safety_entry(fake_llm):
    row = brewbuddy.answer("Is it okay to drink coffee during pregnancy?")
    assert fake_llm[0]["model"] == BIG_MODEL and "kb-003" in row["retrieved_ids"]


def test_model_in_row_comes_from_the_reply_not_the_request(monkeypatch):
    monkeypatch.setattr(brewbuddy, "call_llm", lambda s, u, model=None: LLMReply("x", 1, 1, 0, "served-id"))
    assert brewbuddy.answer("How do I make cold brew at home?")["model"] == "served-id"


def test_latency_is_llm_call_only_total_includes_retrieval(monkeypatch, fake_llm):
    clock = iter([100.0, 100.5, 102.5, 102.5])  # t0, start, after call (latency), after call (total)
    monkeypatch.setattr(brewbuddy.time, "time", lambda: next(clock))
    row = brewbuddy.answer("How do I make cold brew at home?")
    assert (row["latency_s"], row["total_latency_s"]) == (2.0, 2.5)


# --- __main__ through the shared runner

@pytest.mark.parametrize("argv, out", [([], "results_mine.json"), (["--no-routing"], "results_mine_noroute.json"),
                                       (["--out", "results_mine_v2.json"], "results_mine_v2.json")])
def test_main_writes_its_own_results_file(tmp_path, monkeypatch, argv, out):
    import shutil
    shutil.copytree("kb", tmp_path / "kb")
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "questions.txt").write_text("My order hasn't arrived.\n\nHow much is the cold brew 6-pack?\n",
                                                     encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    monkeypatch.setattr(baseline, "call_llm", lambda s, u, model=None: LLMReply("₹540", 100, 20, 0, model))
    monkeypatch.setattr("sys.argv", ["brewbuddy.py", *argv])
    brewbuddy.load_index.cache_clear()
    try:
        runpy.run_path(brewbuddy.__file__, run_name="__main__")
    finally:
        brewbuddy.load_index.cache_clear()
    rows = json.loads((tmp_path / out).read_text(encoding="utf-8"))
    assert [r["route"] for r in rows] == ["skip", "llm"]
    assert rows[1]["model"] == (BIG_MODEL if "--no-routing" in argv else SMALL_MODEL)
    assert rows[1]["answer"] == "₹540"
    assert all(set(r) == ROW_KEYS | {"attempts", "error"} for r in rows)
