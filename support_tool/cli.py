"""Command-line support tool. Display only: every rule lives in store.py.

    python -m support_tool.cli search 9876500011     (phone, order ID or AWB)
    python -m support_tool.cli tickets               (open tickets with suggested replies, editable)
    python -m support_tool.cli tickets --no-edit     (same, without the edit prompts)
    python -m support_tool.cli flags                 (overdue orders, customers with > 1 open ticket)

Nothing is ever sent: a finished reply is printed for support to copy into WhatsApp or email.
"""
import argparse
import sys

from support_tool import store

OVERDUE_MARK = "  << OVERDUE: shipped more than 7 days ago, not delivered"


def format_order(order):
    line = (f"{order['order_id']}  {order['created_at'][:16].replace('T', ' ')}  {order['status']:<9}  "
            f"{order['courier'] or '-':<9}  {order['awb'] or '-':<8}  ₹{order['total']:<5}  {order['items']}")
    return line + (OVERDUE_MARK if store.is_overdue(order) else "")


def cmd_search(conn, query):
    orders = store.search(conn, query)
    if not orders:
        print(f"No orders found for {query!r}. Try a 10-digit phone number, an order ID (DB…) or an AWB.")
        return
    print(f"{orders[0]['customer_name']} ({orders[0]['customer_phone']}): {len(orders)} order(s), newest first")
    for order in orders:
        print("  " + format_order(order))


def edit_reply(suggestion, ask):
    """Returns the final reply, or None if support typed q to stop."""
    answer = ask("Press Enter to keep this reply, type a new reply to replace it, or q to stop: ").strip()
    if answer.lower() == "q":
        return None
    return answer or suggestion


def cmd_tickets(conn, edit, ask=input):
    tickets = store.open_tickets(conn)
    many = store.open_ticket_counts(conn)
    print(f"{len(tickets)} open ticket(s). Replies are drafts only: nothing is sent from here.\n")
    for ticket in tickets:
        order = store.latest_order(conn, ticket["customer_phone"])
        name = order["customer_name"] if order else "unknown customer"
        flag = f"  << {many[ticket['customer_phone']]} OPEN TICKETS" if ticket["customer_phone"] in many else ""
        print(f"=== {ticket['ticket_id']}  {ticket['channel']}  {ticket['created_at'][:16].replace('T', ' ')}  "
              f"{name} ({ticket['customer_phone']}){flag}")
        print(f"Message:      {ticket['message']}")
        print(f"Latest order: {format_order(order) if order else 'none found'}")
        reply = store.suggest_reply(order)
        print(f"Suggested reply:\n  {reply}")
        if edit:
            try:
                reply = edit_reply(reply, ask)
            except EOFError:  # input closed (e.g. piped): keep the suggestion and stop asking
                edit = False
            if reply is None:
                print("Stopped.")
                return
            print(f"Reply to copy (not sent):\n  {reply}")
        print()


def cmd_flags(conn):
    overdue = store.overdue_orders(conn)
    print(f"Orders shipped more than 7 days ago and not delivered (as of {store.iso(store.REFERENCE_DATE)}): "
          f"{len(overdue)}")
    for order in overdue:
        print(f"  {format_order(order)}  [{order['customer_name']}, {order['customer_phone']}]")
    many = store.open_ticket_counts(conn)
    print(f"\nCustomers with more than 1 open ticket: {len(many)}")
    for phone, count in many.items():
        order = store.latest_order(conn, phone)
        ids = [t["ticket_id"] for t in store.open_tickets(conn) if t["customer_phone"] == phone]
        print(f"  {order['customer_name'] if order else '?'} ({phone}): {count} open: {', '.join(ids)}")


def main(argv=None, data_dir=store.DATA_DIR, ask=input):
    parser = argparse.ArgumentParser(prog="python -m support_tool.cli", description="Where is my order? support tool")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("search", help="phone number, order ID or AWB").add_argument("query")
    sub.add_parser("tickets", help="open tickets with suggested replies").add_argument(
        "--no-edit", action="store_true", help="only show the suggestions")
    sub.add_parser("flags", help="overdue orders and customers with more than 1 open ticket")
    args = parser.parse_args(argv)
    try:
        conn = store.load(data_dir)
    except FileNotFoundError as e:
        sys.exit(f"{e.filename} not found. Run: python -m support_tool.generate_data")
    except ValueError as e:
        sys.exit(f"Could not load the data: {e}")
    if args.command == "search":
        cmd_search(conn, args.query)
    elif args.command == "tickets":
        cmd_tickets(conn, edit=not args.no_edit, ask=ask)
    else:
        cmd_flags(conn)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the Windows console (cp1252) can't print ₹ or –
    main()
