"""Offline Autoshop fixture. All prices, items, fees and IDs are synthetic."""
import json
import sys


def offer(life, price, fee):
    return {
        "id": f"demo-{life}",
        "item": {
            "id": f"demo-item-{life}", "name": f"Demo Ring {life}", "baseType": "Iron Ring",
            "rarity": "Rare", "ilvl": 30,
            "requirements": [{"name": "Level", "values": [["10", 0]]}],
            "explicitMods": [f"+{life} to maximum Life"],
        },
        "listing": {"price": {"currency": "exalted", "amount": price}, "fee": fee},
    }


OFFERS = [offer(10, 1, 300), offer(40, 2, 800)]


def search(body):
    query = body["query"]
    filters = query["filters"]
    price = filters["trade_filters"]["filters"]["price"]
    level = filters["req_filters"]["filters"]["lvl"]
    if (body["sort"] != {"price": "asc"} or price["option"] != "exalted"
            or filters["type_filters"]["filters"]["category"]["option"] != "accessory.ring"
            or query.get("type", "Iron Ring") != "Iron Ring"
            or any(group["filters"] for group in query["stats"])
            or not level.get("min", 1) <= 10 <= level["max"]):
        return []
    return [row["id"] for row in OFFERS if row["listing"]["price"]["amount"] <= price["max"]]


def respond(path, body):
    if path.startswith("search/"):
        ids = search(body) if path == "search/poe2/Demo" else []
        return {"id": "demo-rings" if ids else "demo-empty", "total": len(ids), "result": ids}
    # The provider receives a query ID in place of the league on fetch and refresh.
    ids, _, query = path.removeprefix("fetch/").partition("?query=")
    if path.startswith("fetch/") and query == "demo-rings" and body is None:
        by_id = {row["id"]: row for row in OFFERS}
        return {"result": [by_id[key] for key in ids.split(",") if key in by_id]}
    return {"result": []}


if __name__ == "__main__":
    print(json.dumps(respond(**json.load(sys.stdin.buffer))))
