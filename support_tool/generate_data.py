"""Grow the assignment's sample data to about 1,000 orders (and some tickets), reproducibly.

    python -m support_tool.generate_data      -> support_tool/data/orders.csv, tickets.csv

The 4 given orders and 2 given tickets are kept exactly; the only addition is the `shipped_at`
column, which the given orders didn't have (filled in below for the 3 that have shipped).
All names and phone numbers are synthetic.
"""
import csv
import random
from itertools import accumulate
from datetime import datetime, timedelta
from pathlib import Path

from support_tool.store import ORDER_COLUMNS, REFERENCE_DATE, TICKET_COLUMNS, iso

SEED = 42
N_ORDERS = 1000
N_CUSTOMERS = 600
N_EXTRA_TICKETS = 60
DATA_DIR = Path(__file__).parent / "data"

PRICES = {"Cold Brew 6-pack": 540, "Beans 250g": 399, "Instant Coffee": 249}  # from the given rows
AWB_PREFIX = {"Delhivery": "DL", "BlueDart": "BD"}  # the couriers kb-018 names
PINCODES = ["560034", "400050", "110017", "560076", "400076", "110092", "600040", "500081",
            "411014", "700091", "380015", "302017", "226010", "682024", "160017"]
FIRST_NAMES = ["Aarav", "Ananya", "Arjun", "Divya", "Farhan", "Gauri", "Ishaan", "Kavya", "Kabir",
               "Lakshmi", "Manoj", "Neha", "Nikhil", "Pooja", "Priya", "Rahul", "Ritika", "Sanjay",
               "Sneha", "Tanvi", "Varun", "Vikram", "Zoya", "Harsh", "Isha", "Karan", "Simran"]
TICKET_MESSAGES = ["where is my order??", "Order not delivered yet, please check",
                   "kab aayega mera order?", "Tracking link is not updating",
                   "It says delivered but I didn't get it", "Can I change my delivery address?",
                   "One bottle arrived leaking", "Please share the tracking link"]

GIVEN_ORDERS = [  # copied from the assignment; shipped_at added (empty for packed)
    ["DB10231", "9876500011", "Asha R", "2026-11-20T10:12:00", "shipped", "Delhivery", "DL883201",
     "560034", "Cold Brew 6-pack x1", "540", "2026-11-21T16:00:00"],
    ["DB10232", "9876500022", "Rohit K", "2026-11-21T14:40:00", "delivered", "BlueDart", "BD772110",
     "400050", "Beans 250g x2", "798", "2026-11-22T15:30:00"],
    ["DB10233", "9876500011", "Asha R", "2026-11-25T09:05:00", "packed", "", "", "560034",
     "Instant Coffee x3", "747", ""],
    ["DB10234", "9876500033", "Meera S", "2026-11-18T18:22:00", "returned", "Delhivery", "DL883355",
     "110017", "Cold Brew 6-pack x1", "540", "2026-11-19T12:10:00"],
]
GIVEN_TICKETS = [
    ["T501", "9876500011", "2026-11-26T11:00:00", "whatsapp", "where is my order??", "open"],
    ["T502", "9876500033", "2026-11-26T12:30:00", "email", "I never got my coffee, refund please", "open"],
]


def make_customers(rng):
    given_phones = {row[1] for row in GIVEN_ORDERS}
    phones = set()
    while len(phones) < N_CUSTOMERS:
        phone = f"98765{rng.randint(0, 99999):05d}"  # same pattern as the sample phones
        if phone not in given_phones:
            phones.add(phone)
    return [(phone, f"{rng.choice(FIRST_NAMES)} {rng.choice('ABCDGJKMNPRSTV')}", rng.choice(PINCODES))
            for phone in sorted(phones)]


def make_items(rng):
    products = rng.sample(list(PRICES), k=rng.choice([1, 1, 1, 2]))
    lines = [(p, rng.choice([1, 1, 1, 2, 3])) for p in products]
    items = "; ".join(f"{p} x{qty}" for p, qty in lines)
    return items, sum(PRICES[p] * qty for p, qty in lines)


def pick_status(rng, shipped_at):
    """A status that fits the dates: recent shipments are in transit, older ones mostly delivered."""
    if shipped_at is None:
        return "packed"
    days = (REFERENCE_DATE - shipped_at).days
    if days < 3:
        return "shipped"
    if days < 8:
        return rng.choices(["shipped", "delivered"], [40, 60])[0]
    if days < 21:
        return rng.choices(["delivered", "returned", "shipped"], [83, 5, 12])[0]  # some stuck in transit
    return rng.choices(["delivered", "returned"], [94, 6])[0]  # by 3 weeks every parcel has an outcome


def make_orders(rng, customers):
    used_awbs = {row[6] for row in GIVEN_ORDERS}
    # a few customers order often, most order once or twice
    weights = [rng.choice([1, 1, 1, 2, 6]) for _ in customers]
    cum_weights = list(accumulate(weights))  # computed once: per order it was O(customers)
    drafts = []
    for _ in range(N_ORDERS - len(GIVEN_ORDERS)):
        phone, name, pincode = rng.choices(customers, cum_weights=cum_weights)[0]
        created = REFERENCE_DATE - timedelta(minutes=rng.randint(6 * 60, 60 * 24 * 60))  # last 60 days
        shipped = created + timedelta(hours=rng.randint(18, 48))  # ships in 1–2 days (kb-004)
        shipped = shipped if shipped < REFERENCE_DATE else None
        status = pick_status(rng, shipped)
        courier = awb = ""
        if shipped:
            courier = rng.choice(list(AWB_PREFIX))
            while not awb or awb in used_awbs:
                awb = f"{AWB_PREFIX[courier]}{rng.randint(100000, 999999)}"
            used_awbs.add(awb)
        items, total = make_items(rng)
        drafts.append([phone, name, created, status, courier, awb, pincode, items, total, shipped])
    drafts.sort(key=lambda d: d[2])
    # shortcut: generated ids run from DB10235 in date order, so they don't interleave with the given ids
    rows = []
    for i, (phone, name, created, status, courier, awb, pincode, items, total, shipped) in enumerate(drafts):
        rows.append([f"DB{10235 + i}", phone, name, iso(created), status, courier, awb, pincode,
                     items, str(total), iso(shipped) if shipped else ""])
    return GIVEN_ORDERS + rows


def make_tickets(rng, orders):
    # each ticket is about the customer's latest order from the last 25 days, raised in the last 10 days
    latest = {}
    for o in orders[len(GIVEN_ORDERS):]:  # given customers already have their given tickets
        if o[1] not in latest or o[3] > latest[o[1]][3]:
            latest[o[1]] = o
    recent = REFERENCE_DATE - timedelta(days=25)
    candidates = sorted((o for o in latest.values() if datetime.fromisoformat(o[3]) > recent), key=lambda o: o[0])
    drafts = []
    for i in range(N_EXTRA_TICKETS):
        order = rng.choice(candidates)
        start = max(datetime.fromisoformat(order[3]), REFERENCE_DATE - timedelta(days=10))
        created = (start + (REFERENCE_DATE - start) * rng.uniform(0.05, 0.95)).replace(microsecond=0)
        drafts.append([order[1], created, rng.choice(["whatsapp", "email"]), rng.choice(TICKET_MESSAGES),
                       rng.choices(["open", "closed"], [65, 35])[0]])
        if i % 12 == 0:  # some customers chase twice: makes the "> 1 open ticket" flag show up
            follow_up = (created + (REFERENCE_DATE - created) / 2).replace(microsecond=0)
            drafts.append([order[1], follow_up, "whatsapp", "Any update??", "open"])
    drafts.sort(key=lambda d: d[1])
    rows = [[f"T{503 + i}", phone, iso(created), channel, message, status]
            for i, (phone, created, channel, message, status) in enumerate(drafts)]
    return GIVEN_TICKETS + rows


def write_csv(path, columns, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)


def generate(data_dir=DATA_DIR, seed=SEED):
    rng = random.Random(seed)
    orders = make_orders(rng, make_customers(rng))
    tickets = make_tickets(rng, orders)
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    write_csv(Path(data_dir) / "orders.csv", ORDER_COLUMNS, orders)
    write_csv(Path(data_dir) / "tickets.csv", TICKET_COLUMNS, tickets)
    return orders, tickets


if __name__ == "__main__":
    orders, tickets = generate()
    print(f"wrote {len(orders)} orders and {len(tickets)} tickets to {DATA_DIR}")
