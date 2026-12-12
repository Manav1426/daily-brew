"""Structure checks for kb/ and eval/. No API calls. Guards the dataset once it is frozen."""
import pathlib
import re

import pytest

import runner

ROOT = pathlib.Path(__file__).resolve().parent.parent
KB_DIR = ROOT / "kb"

# Text of the five entries given in the assignment PDF, which must stay word for word.
GIVEN = {
    "kb-001": ("storage", "Keep Daily Brew cold brew refrigerated at 2–6°C. Once opened, finish within 7 days. Store coffee beans in an airtight container away from sunlight; use within 4 weeks of opening."),
    "kb-002": ("brewing", "For cold brew at home, mix 1 part coarse-ground coffee with 8 parts cold water, steep in the fridge for 12–16 hours, then strain."),
    "kb-003": ("health-safety", "Daily Brew products are food, not medicine. For pregnancy, heart conditions, or medication questions, advise the customer to consult their doctor. Never give medical advice."),
    "kb-004": ("orders", "Orders ship in 1–2 business days. Delivery takes 3–7 business days depending on pin code. For order status, ask for the order number and hand over to the support team."),
    "kb-005": ("caffeine", "One 200 ml bottle of Daily Brew cold brew has about 150 mg caffeine. One cup of our instant coffee has about 60 mg."),
}


def parse_kb():
    entries = {}
    for path in sorted(KB_DIR.iterdir()):
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 3, path.name
        m_id = re.fullmatch(r"- id: (kb-\d{3})", lines[0])
        m_topic = re.fullmatch(r"  topic: ([a-z-]+)", lines[1])
        m_text = re.fullmatch(r"  text: (.+)", lines[2])
        assert m_id and m_topic and m_text, path.name
        assert path.name == f"{m_id[1]}.yaml"
        entries[m_id[1]] = (m_topic[1], m_text[1])
    return entries


def expected_rows():
    rows = [line for line in (ROOT / "eval" / "expected.md").read_text(encoding="utf-8").splitlines()
            if re.match(r"\| \d+ \|", line)]
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows]


def test_kb_folder_holds_only_entry_files():
    # baseline.load_kb() pastes every file in kb/ into the prompt
    assert all(p.is_file() and p.suffix == ".yaml" for p in KB_DIR.iterdir())


def test_given_entries_copied_exactly():
    entries = parse_kb()
    for kb_id, given in GIVEN.items():
        assert entries[kb_id] == given, kb_id


def test_kb_has_5_given_plus_10_to_15_more():
    assert 15 <= len(parse_kb()) <= 20


def test_kb_covers_required_topics():
    topics = {topic for topic, _ in parse_kb().values()}
    assert {"brewing", "storage", "caffeine", "products", "offers", "orders"} <= topics


def test_exactly_15_questions_no_blank_or_padded_lines():
    raw = (ROOT / "eval" / "questions.txt").read_text(encoding="utf-8").splitlines()
    assert len(raw) == 15 and all(line and line == line.strip() for line in raw)
    assert runner.load_questions(str(ROOT / "eval" / "questions.txt")) == raw


def test_expected_has_one_row_per_question_in_order():
    questions = runner.load_questions(str(ROOT / "eval" / "questions.txt"))
    rows = expected_rows()
    assert [int(r[0]) for r in rows] == list(range(1, 16))
    for (num, shown, *_), question in zip(rows, questions):
        assert question.startswith(shown.split(" …")[0]), num


def test_every_cited_kb_entry_exists_and_only_q5_q9_cite_none():
    kb_ids = set(parse_kb())
    for num, _, must, must_not, cited in expected_rows():
        assert must and must_not, num
        ids = set(re.findall(r"kb-\d{3}", cited))
        assert ids <= kb_ids, num
        assert (not ids) == (num in {"5", "9"}), num


@pytest.mark.parametrize("word", ["recycl", "IPL", "cricket", "plastic", "glass"])
def test_intentionally_unanswerable_topics_are_not_in_kb(word):
    assert all(word.lower() not in text.lower() for _, text in parse_kb().values())
