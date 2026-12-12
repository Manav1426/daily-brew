"""Order data for the support tool: CSV -> in-memory SQLite, then search, flags and suggested replies.
No printing here (cli.py does that), so all of it can be tested directly."""
import csv
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

# "Today" for the flags. Fixed, never the system clock, so the flags are reproducible:
# the day after the last sample ticket (T502, 2026-11-26).
REFERENCE_DATE = datetime(2026, 11, 27, 0, 0, 0)
OVERDUE_AFTER = timedelta(days=7)
DATA_DIR = Path(__file__).parent / "data"

ORDER_COLUMNS = ["order_id", "customer_phone", "customer_name", "created_at", "status", "courier",
                 "awb", "pincode", "items", "total", "shipped_at"]  # given schema + shipped_at
TICKET_COLUMNS = ["ticket_id", "customer_phone", "created_at", "channel", "message", "status"]
ORDER_STATUSES = {"packed", "shipped", "delivered", "returned"}
TICKET_STATUSES = {"open", "closed"}

SCHEMA = """
CREATE TABLE orders (
    order_id TEXT PRIMARY KEY COLLATE NOCASE,  -- case-insensitive match, and an index for free
    customer_phone TEXT NOT NULL, customer_name TEXT, created_at TEXT NOT NULL, status TEXT NOT NULL,
    courier TEXT, awb TEXT COLLATE NOCASE, pincode TEXT, items TEXT, total INTEGER, shipped_at TEXT);
CREATE INDEX orders_by_phone ON orders (customer_phone, created_at);
CREATE INDEX orders_by_awb ON orders (awb);
CREATE TABLE tickets (
    ticket_id TEXT PRIMARY KEY, customer_phone TEXT NOT NULL, created_at TEXT NOT NULL,
    channel TEXT, message TEXT, status TEXT NOT NULL);
CREATE INDEX tickets_by_phone ON tickets (customer_phone, status);
"""


def iso(dt):
    return dt.isoformat(timespec="seconds")


def normalise_phone(text):
    """Last 10 digits, so '+91 98765 00011' and '9876500011' match. None if there aren't 10."""
    digits = re.sub(r"\D", "", text)
    return digits[-10:] if len(digits) >= 10 else None


def _check_date(value, field):
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return f"{field} is not an ISO date: {value!r}"
    return None


def check_order(row):
    if row["status"] not in ORDER_STATUSES:
        return f"unknown status {row['status']!r}"
    if not normalise_phone(row["customer_phone"]):
        return f"bad phone number {row['customer_phone']!r}"
    if not row["total"].isdigit():
        return f"total is not a whole number: {row['total']!r}"
    problem = _check_date(row["created_at"], "created_at")
    if problem or row["status"] == "packed":
        return problem or ("a packed order has a shipped_at date" if row["shipped_at"] else None)
    return _check_date(row["shipped_at"], "shipped_at")


def check_ticket(row):
    if row["status"] not in TICKET_STATUSES:
        return f"unknown status {row['status']!r}"
    if not normalise_phone(row["customer_phone"]):
        return f"bad phone number {row['customer_phone']!r}"
    return _check_date(row["created_at"], "created_at")


def read_csv(path, columns, check_row):
    """All rows, or a ValueError naming the file, line and reason. A bad row is never dropped silently."""
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path}: missing columns {missing}")
        rows = []
        for row in reader:
            problem = check_row(row)
            if problem:
                raise ValueError(f"{path} line {reader.line_num}: {problem}")
            rows.append(row)
    return rows


def load(data_dir=DATA_DIR):
    """Read both CSVs (the source of truth) into a fresh in-memory SQLite database."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    orders_path, tickets_path = Path(data_dir) / "orders.csv", Path(data_dir) / "tickets.csv"
    for row in read_csv(orders_path, ORDER_COLUMNS, check_order):
        try:
            conn.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (row["order_id"], normalise_phone(row["customer_phone"]), row["customer_name"],
                          row["created_at"], row["status"], row["courier"] or None, row["awb"] or None,
                          row["pincode"], row["items"], int(row["total"]), row["shipped_at"] or None))
        except sqlite3.IntegrityError:
            raise ValueError(f"{orders_path}: duplicate order id {row['order_id']}") from None
    for row in read_csv(tickets_path, TICKET_COLUMNS, check_ticket):
        try:
            conn.execute("INSERT INTO tickets VALUES (?, ?, ?, ?, ?, ?)",
                         (row["ticket_id"], normalise_phone(row["customer_phone"]), row["created_at"],
                          row["channel"], row["message"], row["status"]))
        except sqlite3.IntegrityError:
            raise ValueError(f"{tickets_path}: duplicate ticket id {row['ticket_id']}") from None
    return conn


def orders_for_phone(conn, phone):
    return conn.execute("SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC, order_id DESC",
                        (phone,)).fetchall()


def search(conn, query):
    """Phone number, order ID or AWB -> all of that customer's orders, newest first. [] if nothing matches."""
    query = query.strip()
    phone = None if re.search(r"[A-Za-z]", query) else normalise_phone(query)
    if phone is None:
        hit = conn.execute("SELECT customer_phone FROM orders WHERE order_id = ? OR awb = ?",
                           (query, query)).fetchone()
        if hit is None:
            return []
        phone = hit["customer_phone"]
    return orders_for_phone(conn, phone)


def latest_order(conn, phone):
    orders = orders_for_phone(conn, phone)
    return orders[0] if orders else None


def is_overdue(order, today=REFERENCE_DATE):
    """Shipped more than 7 days ago and still not delivered."""
    return order["status"] == "shipped" and today - datetime.fromisoformat(order["shipped_at"]) > OVERDUE_AFTER


def overdue_orders(conn, today=REFERENCE_DATE):
    cutoff = iso(today - OVERDUE_AFTER)  # same rule as is_overdue: shipped_at < today - 7 days
    return conn.execute("SELECT * FROM orders WHERE status = 'shipped' AND shipped_at < ? ORDER BY shipped_at",
                        (cutoff,)).fetchall()


def open_tickets(conn):
    return conn.execute("SELECT * FROM tickets WHERE status = 'open' ORDER BY created_at, ticket_id").fetchall()


def open_ticket_counts(conn):
    """{phone: number of open tickets} for customers with more than one."""
    rows = conn.execute("SELECT customer_phone, COUNT(*) AS n FROM tickets WHERE status = 'open' "
                        "GROUP BY customer_phone HAVING n > 1 ORDER BY n DESC, customer_phone").fetchall()
    return {r["customer_phone"]: r["n"] for r in rows}


def suggest_reply(order, today=REFERENCE_DATE):
    """One template per status. Each states only what the order record shows, so it still reads right when
    the customer's message disagrees with the record (e.g. "never got it" on a delivered or returned order)."""
    if order is None:
        return ("Hi! I couldn't find an order linked to this number. Could you share your order ID "
                "(it starts with DB)? I'll check it right away.")
    name = order["customer_name"].split()[0]
    oid, courier, awb = order["order_id"], order["courier"], order["awb"]
    if order["status"] == "packed":
        return (f"Hi {name}, your order {oid} is packed and will ship within 1–2 business days. "
                "You'll get a tracking link by SMS and WhatsApp as soon as it ships.")
    if order["status"] == "shipped" and is_overdue(order, today):
        return (f"Hi {name}, I'm sorry your order {oid} is taking longer than usual. It shipped with {courier} "
                f"(AWB {awb}) on {order['shipped_at'][:10]}, and I've raised it with the courier. "
                "I'll update you as soon as I hear back.")
    if order["status"] == "shipped":
        return (f"Hi {name}, your order {oid} is on its way with {courier} (AWB {awb}). "
                "Delivery usually takes 3–7 business days after shipping.")
    if order["status"] == "delivered":
        return (f"Hi {name}, our records show your order {oid} was delivered by {courier} (AWB {awb}). "
                "If you haven't received it, please reply here and I'll raise it with the courier right away.")
    return (f"Hi {name}, our records show your order {oid} was returned to us by {courier} (AWB {awb}), "
            "so it didn't reach you. I'm sorry about that. I'm checking the refund status and will update you shortly.")
