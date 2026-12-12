"""Part C tests: search, flags, replies and CSV checks on the 4 given orders + 2 given tickets,
plus sanity checks on the generated 1,000-order data. No network, no real data folder touched."""
import csv
from datetime import datetime, timedelta

import pytest

from support_tool import cli, generate_data, store
from support_tool.generate_data import GIVEN_ORDERS, GIVEN_TICKETS


def write(path, columns, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns)
        w.writerows(rows)


@pytest.fixture
def given(tmp_path):
    """A data folder with only the assignment's sample rows."""
    write(tmp_path / "orders.csv", store.ORDER_COLUMNS, GIVEN_ORDERS)
    write(tmp_path / "tickets.csv", store.TICKET_COLUMNS, GIVEN_TICKETS)
    return tmp_path


def ids(orders):
    return [o["order_id"] for o in orders]


# --- search

@pytest.mark.parametrize("query", ["9876500011", "+91 98765 00011", "098765-00011", " 9876500011 "])
def test_search_by_phone_newest_first(given, query):
    assert ids(store.search(store.load(given), query)) == ["DB10233", "DB10231"]


@pytest.mark.parametrize("query", ["DB10231", "db10231", "DB10233", "DL883201", "dl883201"])
def test_order_id_or_awb_shows_all_of_that_customers_orders(given, query):
    assert ids(store.search(store.load(given), query)) == ["DB10233", "DB10231"]


def test_search_by_lowercase_awb_finds_rohit(given):
    (order,) = store.search(store.load(given), "bd772110")
    assert (order["order_id"], order["customer_name"]) == ("DB10232", "Rohit K")


@pytest.mark.parametrize("query", ["", "   ", "DB99999", "12345", "9999999999", "XX000000"])
def test_unknown_or_empty_search_returns_nothing(given, query):
    assert store.search(store.load(given), query) == []


def test_phone_normalisation():
    assert store.normalise_phone("+91 98765 00011") == "9876500011"
    assert store.normalise_phone("12345") is None


# --- latest order and suggested replies

def test_latest_order_for_the_given_tickets(given):
    conn = store.load(given)
    assert store.latest_order(conn, "9876500011")["order_id"] == "DB10233"   # T501 → packed
    assert store.latest_order(conn, "9876500011")["status"] == "packed"
    assert store.latest_order(conn, "9876500033")["status"] == "returned"    # T502 → returned


def test_one_reply_per_status_naming_the_order(given):
    conn = store.load(given)
    replies = {o["status"]: store.suggest_reply(o) for o in conn.execute("SELECT * FROM orders")}
    assert set(replies) == {"packed", "shipped", "delivered", "returned"}
    assert "DB10233" in replies["packed"] and "1–2 business days" in replies["packed"]
    assert "DL883201" in replies["shipped"] and "on its way" in replies["shipped"]
    assert "BD772110" in replies["delivered"] and "haven't received" in replies["delivered"]


def test_returned_reply_fits_never_got_it_ticket_without_promising_a_refund(given):
    reply = store.suggest_reply(store.latest_order(store.load(given), "9876500033"))  # T502 vs DB10234
    assert "returned" in reply and "didn't reach you" in reply
    assert "checking the refund status" in reply and "will refund" not in reply and "delivered" not in reply


def test_overdue_shipped_order_gets_an_apology(given):
    order = store.search(store.load(given), "DB10231")[1]
    late = datetime.fromisoformat(order["shipped_at"]) + timedelta(days=8)
    assert "longer than usual" in store.suggest_reply(order, today=late)
    assert "on its way" in store.suggest_reply(order)  # as of REFERENCE_DATE it's 5 days: not overdue


def test_no_order_found_asks_for_the_order_id():
    assert "order ID" in store.suggest_reply(None)


# --- flags

def test_overdue_flag_on_both_sides_of_the_7_day_boundary(given):
    conn = store.load(given)
    shipped = datetime.fromisoformat("2026-11-21T16:00:00")  # DB10231
    order = store.search(conn, "DB10231")[1]
    for today, expected in [(shipped + timedelta(days=7), False),
                            (shipped + timedelta(days=7, seconds=1), True),
                            (shipped + timedelta(days=30), True)]:
        assert store.is_overdue(order, today) is expected
        assert ("DB10231" in ids(store.overdue_orders(conn, today))) is expected


def test_delivered_returned_and_packed_are_never_overdue(given):
    conn = store.load(given)
    far_future = datetime(2027, 6, 1)
    assert ids(store.overdue_orders(conn, far_future)) == ["DB10231"]


def test_customer_with_two_open_tickets_is_flagged(given):
    extra = [["T900", "+91 98765 00011", "2026-11-26T15:00:00", "email", "any update?", "open"],
             ["T901", "9876500033", "2026-11-26T16:00:00", "email", "hello?", "closed"]]
    write(given / "tickets.csv", store.TICKET_COLUMNS, GIVEN_TICKETS + extra)
    assert store.open_ticket_counts(store.load(given)) == {"9876500011": 2}  # closed tickets don't count


def test_given_tickets_alone_flag_nobody(given):
    assert store.open_ticket_counts(store.load(given)) == {}


# --- CSV checks: a bad file is reported, never silently loaded

def test_missing_column_is_reported(given):
    write(given / "orders.csv", store.ORDER_COLUMNS[:-1], [r[:-1] for r in GIVEN_ORDERS])
    with pytest.raises(ValueError, match=r"missing columns \['shipped_at'\]"):
        store.load(given)


@pytest.mark.parametrize("field, value, reason", [
    (4, "lost", "unknown status"), (3, "yesterday", "created_at is not an ISO date"),
    (9, "5.40", "total is not a whole number"), (1, "123", "bad phone number")])
def test_bad_row_is_reported_with_its_line_number(given, field, value, reason):
    rows = [list(r) for r in GIVEN_ORDERS]
    rows[2][field] = value
    write(given / "orders.csv", store.ORDER_COLUMNS, rows)
    with pytest.raises(ValueError, match=f"line 4: {reason}"):
        store.load(given)


def test_duplicate_order_id_is_reported(given):
    write(given / "orders.csv", store.ORDER_COLUMNS, GIVEN_ORDERS + [GIVEN_ORDERS[0]])
    with pytest.raises(ValueError, match="duplicate order id DB10231"):
        store.load(given)


# --- generated data

@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    orders, tickets = generate_data.generate(folder)
    return folder, orders, tickets


def test_about_1000_orders_with_unique_ids_and_the_given_rows_first(generated):
    folder, orders, tickets = generated
    assert len(orders) == 1000
    assert len({o[0] for o in orders}) == 1000
    assert orders[:4] == GIVEN_ORDERS and tickets[:2] == GIVEN_TICKETS
    store.load(folder)  # passes every CSV check


def test_generated_rows_are_internally_consistent(generated):
    _, orders, _ = generated
    for (oid, phone, name, created, status, courier, awb, pin, items, total, shipped) in orders:
        lines = [item.rsplit(" x", 1) for item in items.split("; ")]
        assert int(total) == sum(generate_data.PRICES[p] * int(q) for p, q in lines), oid
        if status == "packed":
            assert courier == awb == shipped == "", oid
        else:
            assert awb.startswith(generate_data.AWB_PREFIX[courier]), oid
            assert created <= shipped <= store.iso(store.REFERENCE_DATE), oid
        assert created < store.iso(store.REFERENCE_DATE)


def test_awbs_unique_and_repeat_customers_exist(generated):
    _, orders, _ = generated
    awbs = [o[6] for o in orders if o[6]]
    assert len(awbs) == len(set(awbs))
    phones = [o[1] for o in orders]
    assert any(phones.count(p) > 1 for p in set(phones))


def test_generated_flags_have_cases_to_show(generated):
    conn = store.load(generated[0])
    assert store.overdue_orders(conn) and store.open_ticket_counts(conn)


def test_tickets_come_after_the_customers_latest_order(generated):
    folder, _, tickets = generated
    conn = store.load(folder)
    for ticket in tickets[2:]:
        assert store.latest_order(conn, ticket[1])["created_at"] <= ticket[2] < store.iso(store.REFERENCE_DATE)


def test_same_seed_same_data(tmp_path, generated):
    assert generate_data.generate(tmp_path) == generated[1:]


# --- CLI

def test_cli_search_and_no_results(given, capsys):
    cli.main(["search", "bd772110"], data_dir=given)
    assert "DB10232" in capsys.readouterr().out
    cli.main(["search", "nobody"], data_dir=given)
    assert "No orders found" in capsys.readouterr().out


def test_cli_tickets_edit_keep_replace_and_stop(given, capsys):
    answers = iter(["", "Hi Meera, edited reply."])
    cli.main(["tickets"], data_dir=given, ask=lambda prompt: next(answers))
    out = capsys.readouterr().out
    assert "T501" in out and "DB10233" in out and "packed" in out
    assert "Reply to copy (not sent):\n  Hi Asha, your order DB10233 is packed" in out   # kept
    assert "Reply to copy (not sent):\n  Hi Meera, edited reply." in out                 # replaced
    cli.main(["tickets"], data_dir=given, ask=lambda prompt: "q")
    assert "Stopped." in capsys.readouterr().out


def test_cli_tickets_no_edit_never_asks(given, capsys):
    def ask(prompt):
        raise AssertionError("asked for input")
    cli.main(["tickets", "--no-edit"], data_dir=given, ask=ask)
    assert "Suggested reply" in capsys.readouterr().out


def test_cli_flags_and_missing_data(given, tmp_path, capsys):
    cli.main(["flags"], data_dir=given)
    assert "not delivered (as of 2026-11-27T00:00:00): 0" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="generate_data"):
        cli.main(["flags"], data_dir=tmp_path / "nowhere")
