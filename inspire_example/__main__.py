# Copyright 2025-2026 Fulfillment WMS
# Licensed under the Apache License, Version 2.0: http://www.apache.org/licenses/LICENSE-2.0
"""
A console tour of the INSPIRE public REST API. Set INSPIRE_API_KEY to an API key, then run one of:

    python -m inspire_example                     the tour: warehouses, newest orders, one order in full
    python -m inspire_example warehouses
    python -m inspire_example accounts
    python -m inspire_example orders [STATUS]     e.g. orders WAITING_PICK
    python -m inspire_example order ORDER_ID
    python -m inspire_example inventory [ITEMCODE]
    python -m inspire_example tasks
"""

import os
import sys

from .client import InspireApiError, InspireClient


def warehouses(inspire):
    """GET /v1/api/pub/lists/facilities/query: the key's user's warehouses."""
    rows = inspire.get("v1/api/pub/lists/facilities/query")
    print(f"Warehouses ({len(rows)})")
    for w in rows:
        print(f"  {w.get('code') or '':<8} {w.get('name', ''):<30} {w['id']}")


def accounts(inspire):
    """GET /v1/api/pub/lists/accounts/query: the key's user's client accounts."""
    rows = inspire.get("v1/api/pub/lists/accounts/query")
    print(f"Client accounts ({len(rows)})")
    for a in rows:
        print(f"  {a.get('code') or '':<12} {a.get('name', ''):<30} {a['id']}")


def orders(inspire, status=None, limit=10):
    """POST /v1/api/pub/order/orders/query: shipping orders, newest first (a status narrows them)."""
    query = {"limit": limit}
    if status:
        query["statuses"] = [status.upper()]
    rows = inspire.post("v1/api/pub/order/orders/query", query)
    print(f"Shipping orders{' ' + status.upper() if status else ''}, newest first ({len(rows)})")
    for o in rows:
        print(f"  {o['trans_number']:<16} {o.get('order_number') or '':<14} {o.get('status_name', ''):<24} "
              f"{o.get('account', ''):<18} {o.get('pieces', 0)} pcs")
        if o.get("waiting_for"):
            print(f"                   on hold / issue: {o['waiting_for']}")
    return rows


def order(inspire, order_id):
    """GET /v1/api/pub/order/orders/{id}: one order as INSPIRE has it now, lines and packages."""
    o = inspire.get(f"v1/api/pub/order/orders/{order_id}")
    print(f"Order {o['trans_number']} ({o.get('order_number') or ''})")
    print(f"  status:    {o.get('status')}")
    print(f"  warehouse: {o.get('warehouse') or ''}")
    print(f"  carrier:   {o.get('carrier') or ''} {o.get('ship_method') or ''}")
    if o.get("completed_on"):
        print(f"  shipped:   {o['completed_on']}")
    print("  lines:")
    for line in o.get("lines", []):
        print(f"    {line['itemcode']:<24} ordered {line.get('ordered')!s:<6} shipped {line.get('done') or 0}")
    for p in o.get("packages", []):
        print(f"  package {p.get('parcelid')} tracking {p.get('tracking_code') or ''}")


def inventory(inspire, itemcode=None):
    """POST /v1/api/pub/inv/query: stock summed per item, account and warehouse (an item code narrows it)."""
    rows = inspire.post("v1/api/pub/inv/query", {"itemcode": itemcode} if itemcode else {})
    print(f"Inventory ({len(rows)} rows)")
    for r in rows[:25]:
        print(f"  {r['itemcode']:<24} {r.get('internalstatus', ''):<12} {r.get('facility_name', ''):<20} {r.get('qty_pcs_total', 0):>8} pcs")
    if len(rows) > 25:
        print("  ...")


def tasks(inspire):
    """POST /v1/api/pub/mtask/query: warehouse task stops still open."""
    rows = inspire.post("v1/api/pub/mtask/query", {
        "statuses": ["PENDING", "RELEASED_UNASSIGNED", "RELEASED_ASSIGNED", "WORKING"], "limit": 20})
    print(f"Open warehouse tasks ({len(rows)})")
    for t in rows:
        print(f"  {t.get('kind', ''):<14} {t.get('reference') or '':<12} {t.get('status', ''):<20} "
              f"{t.get('location') or '':<12} {t.get('itemcode') or ''}")


def tour(inspire):
    """Warehouses, the newest shipping orders, then the first one in full."""
    print(f"INSPIRE at {inspire.api_base}\n")
    warehouses(inspire)
    print()
    rows = orders(inspire, None, 5)
    if rows:
        print()
        order(inspire, rows[0]["order_id"])


def main(argv):
    key = os.environ.get("INSPIRE_API_KEY")
    if not key:
        print("Set INSPIRE_API_KEY to your INSPIRE API key (Admin > Security > Users > a user > API keys).", file=sys.stderr)
        return 2
    inspire = InspireClient.from_api_key(key)
    command = argv[0] if argv else "tour"
    arg = argv[1] if len(argv) > 1 else None
    try:
        if command == "tour":
            tour(inspire)
        elif command == "warehouses":
            warehouses(inspire)
        elif command == "accounts":
            accounts(inspire)
        elif command == "orders":
            orders(inspire, arg)
        elif command == "order":
            if not arg:
                print("order needs an order_id (from the orders list)", file=sys.stderr)
                return 2
            order(inspire, arg)
        elif command == "inventory":
            inventory(inspire, arg)
        elif command == "tasks":
            tasks(inspire)
        else:
            print("Commands: tour, warehouses, accounts, orders [STATUS], order ORDER_ID, inventory [ITEMCODE], tasks", file=sys.stderr)
            return 2
        print(f"\nCalls left this minute: {inspire.rate_limit_remaining}")
        return 0
    except InspireApiError as e:
        # every refusal says what to do: NoPermission names the permission to ask for, RateLimited when to try again
        print(f"INSPIRE refused the call: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
