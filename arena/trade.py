"""Build bounded trade searches and normalize their results for the local dashboard."""
import json
import re
import time
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.parse import quote
from urllib.request import Request, urlopen

from .sync import demo_provider, request_trade

LEAGUES_URL = "https://www.pathofexile.com/api/trade2/data/leagues"
CATEGORY = {
    "Weapon 1": "weapon.bow", "Weapon 2": "armour.quiver",
    "Helmet": "armour.helmet", "Body Armour": "armour.chest",
    "Boots": "armour.boots", "Gloves": "armour.gloves",
    "Amulet": "accessory.amulet", "Belt": "accessory.belt",
    "Ring 1": "accessory.ring", "Ring 2": "accessory.ring",
}
DEFENCE = {"life": 1, "elemental_resistance": 1.55, "chaos_resistance": 1.15}
QUIVER = {1202301673: 14, 1241625305: .59, 1839076647: .48, 4067062424: .9,
          1573130764: .9, 1754445556: 1.1, 3032590688: 1.1}
TOKEN = re.compile(r"[A-Za-z0-9_-]{1,1500}")


def checked_token(value, field):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError(f"Invalid {field}")
    return value


def number(value, default, minimum, maximum):
    if value is None or value == "":
        return default
    result = float(value)
    if minimum <= result <= maximum:
        return result
    raise ValueError(f"Expected a number between {minimum} and {maximum}")


def _current_league():
    """Require a single non-permanent softcore trade market in the PoE2 realm."""
    req = Request(LEAGUES_URL, headers={"Accept": "application/json", "User-Agent": "PoE2AITheoryCrafter/1.0"})
    try:
        with urlopen(req, timeout=10) as response:
            data = json.loads(response.read(256 * 1024))
    except (OSError, HTTPException, ValueError):
        raise ValueError("Could not read trade leagues. Specify your league explicitly.") from None
    rows = data.get("result") if isinstance(data, dict) else None
    candidates = set()
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict) or row.get("realm") != "poe2":
                continue
            name = row.get("id")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Incomplete trade league data. Specify your league explicitly.")
            if not re.search(r"\b(Standard|Hardcore|HC|SSF|Ruthless)\b", name, re.I):
                candidates.add(name.strip())
    if len(candidates) != 1:
        raise ValueError("Cannot identify a single current PoE2 softcore league. Specify your league explicitly.")
    return candidates.pop()


def resolve_league(league=None, *, refresh=False):
    """Return the raw market name. Never silently refresh in a different league."""
    if league is None or (isinstance(league, str) and not league.strip()):
        if refresh:
            raise ValueError("Refresh requires the original search league.")
        league = "Demo" if demo_provider() else _current_league()
    if (not isinstance(league, str) or len(league) > 100 or league.strip() in ("", ".", "..")
            or not re.fullmatch(r"[\w .'-]+", league)):
        raise ValueError("Invalid league name")
    return league.strip()


def league_path(payload):
    return quote(resolve_league(payload.get("league"), refresh=payload.get("action") == "refresh"), safe="")


def stat_filter(key, value, weight=False, domain="explicit"):
    stat = f"{domain}.stat_{key}" if isinstance(key, int) else f"pseudo.pseudo_total_{key}"
    return {"id": stat, "value": {"weight" if weight else "min": value}}


def make_query(payload):
    slot = payload.get("slot") or "Weapon 1"
    if slot not in CATEGORY:
        raise ValueError("Unknown gear slot")
    category = payload.get("category") or CATEGORY[slot]
    if category != CATEGORY[slot] and not (slot in ("Weapon 1", "Weapon 2")
            and isinstance(category, str) and re.fullmatch(r"weapon\.[a-z0-9]{2,25}|armour\.(?:quiver|shield|focus|buckler)",category)):
        raise ValueError("Invalid equipment category")
    preset = payload.get("preset") or ("dps" if category.startswith("weapon.") else
                                       "rod" if category == "armour.quiver" else "defence")
    req = {"lvl": {"max": number(payload.get("level"), 100, 1, 100)}}
    minimum = number(payload.get("minLevel"), None, 1, 100)
    if minimum is not None:
        if minimum > req["lvl"]["max"]:
            raise ValueError("Minimum required level exceeds the maximum.")
        req["lvl"]["min"] = minimum
    for stat in ("str", "dex", "int"):
        cap = number(payload.get(stat), None, 0, 10000)
        if cap is not None:
            req[stat] = {"max": cap}
    currency = payload.get("currency") or "exalted"
    if currency not in {"exalted", "chaos", "divine", "regal", "alchemy"}:
        raise ValueError("Unknown price currency")
    filters = {"type_filters": {"filters": {"category": {"option": category},
                                          "rarity": {"option": "rare"}}},
               "req_filters": {"filters": req},
               "trade_filters": {"filters": {"price": {
                   "option": currency, "max": number(payload.get("price"), 10, 0, 100000)}}}}
    query = {"status": {"option": "securable"}, "stats": [{"type": "and", "filters": []}],
             "filters": filters}
    base = payload.get("base")
    if base:
        if not isinstance(base, str) or len(base) > 100:
            raise ValueError("Invalid base type")
        query["type"] = base
    sort = "price"
    if category.startswith("weapon."):
        if category != "weapon.bow" and preset not in ("cheap", "dps", "physical"):
            raise ValueError("Choose a general weapon preset for this category")
        floor = number(payload.get("minDps"), None, 0, 100000)
        if floor:
            filters["equipment_filters"]={"filters":{"dps":{"min":floor}}}
        sort = {"deadeye": "statgroup.0", "swift": "statgroup.0", "dps": "dps", "physical": "pdps", "elemental": "dps",
                "gem": "dps", "extra": "dps", "cheap": "price"}.get(preset)
        if sort is None:
            raise ValueError("Unknown bow search preset")
        if preset in ("deadeye", "swift"):
            # Approximate added damage per attack on campaign bows. PoB does the final ranking.
            damage = {1509134228:.48,1940865751:1.9,3336890334:1.12,709508406:.92,1037193709:.92}
            mods = {**damage,1202301673:20,387439868:.61,2694482655:.15,2375316951:.06}
            if preset == "swift": mods[681332047]=2.05
            weighted = [stat_filter(k,v,True,domain)
                        for domain,weights in (("explicit",mods),("rune",damage),("fractured",mods))
                        for k,v in weights.items()]
            query["stats"]=[{"type":"weight","filters":weighted,"value":{"min":1}}]
        required = {"elemental": (387439868, 30), "gem": (1202301673, 2),
                    "extra": (2463230181, 1)}.get(preset)
        if required:
            query["stats"][0]["filters"].append(stat_filter(*required))
    elif category == "armour.quiver":
        if preset not in {"rod", "fast", "cheap"}:
            raise ValueError("Unknown quiver search preset")
        if preset != "cheap":
            weights = {**QUIVER, 681332047: 1.6 if preset == "fast" else .0}
            weighted = [stat_filter(key, value, True, domain)
                        for key, value in weights.items() if value
                        for domain in (("explicit", "implicit") if key in
                                       {681332047, 1573130764, 1754445556, 3032590688}
                                       else ("explicit",))]
            query["stats"] = [{"type": "weight", "filters": weighted, "value": {"min": 15}}]
            sort = "statgroup.0"
    else:
        if preset not in {"defence", "life", "resist", "cheap"}:
            raise ValueError("Unknown armour search preset")
        if preset != "cheap":
            weights = dict(DEFENCE)
            if preset == "life":
                weights["life"] = 2.5
            if preset == "resist":
                weights["elemental_resistance"] = 3
            if slot == "Boots":
                weights[2250533757] = 20
            query["stats"] = [{"type": "weight", "filters": [stat_filter(k, v, True)
                                for k, v in weights.items()], "value": {"min": 25}}]
            sort = "statgroup.0"
    required = []
    for field, key in (("life", "life"), ("resist", "elemental_resistance"),
                       ("chaosRes", "chaos_resistance"), ("move", 2250533757)):
        value = number(payload.get(field), None, 0, 1000)
        if value:
            required.append(stat_filter(key, value))
    if required:
        query["stats"].append({"type": "and", "filters": required})
    return {"query": query, "sort": {sort: "asc" if sort == "price" else "desc"}}


def clean(value):
    if isinstance(value, dict):
        value = value["description"]
    return re.sub(r"\[(?:[^\]|]+\|)?([^\]]+)\]", r"\1", value)


def attributes(item, field):
    return {clean(v["name"]): v["values"][0][0] for v in item.get(field, []) if v.get("values")}


def raw_item(item):
    props = attributes(item, "properties")
    req = attributes(item, "requirements")
    rarity = item.get("rarity", "Rare").upper()
    lines = [f"Rarity: {rarity}"]
    if item.get("name"):
        lines.append(clean(item["name"]))
    lines.append(clean(item["baseType"]))
    for name, label in (("Evasion Rating", "Evasion"), ("Energy Shield", "Energy Shield"),
                        ("Armour", "Armour"), ("Runic Ward", "Runic Ward")):
        if name in props:
            lines.append(f"{label}: {props[name]}")
    lines += [f"Unique ID: {item['id']}", f"Item Level: {item['ilvl']}",
              f"LevelReq: {req.get('Level', '1')}"]
    if "Quality" in props:
        lines.append("Quality: " + props["Quality"].strip("+%"))
    if "Charm Slots" in props:
        lines.append("Charm Slots: " + props["Charm Slots"])
    if item.get("sockets"):
        lines.append("Sockets: " + " ".join("S" for _ in item["sockets"]))
        lines.extend("Rune: " + clean(x["typeLine"]) for x in item.get("socketedItems", []))
    mods = ["{enchant}{rune}" + clean(m) for m in item.get("runeMods", [])]
    mods.extend(clean(m) for m in item.get("implicitMods", []))
    lines += [f"Implicits: {len(mods)}", *mods]
    lines.extend(clean(m) for m in item.get("explicitMods", []))
    if item.get("duplicated") or item.get("mirrored"):
        lines.append("Mirrored")
    if item.get("sanctified"):
        lines.append("Sanctified")
    if item.get("corrupted"):
        lines.append("Corrupted")
    return "\n".join(lines)


def trade_url(league, query_id):
    if demo_provider():
        return None
    return f"https://www.pathofexile.com/trade2/search/poe2/{league}/{query_id}"


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def normalized(row, query_id, league, slot):
    item, listing = row["item"], row["listing"]
    return {"id": row["id"], "itemId": item.get("id"), "queryId": query_id,
            "slot": slot, "name": clean(item.get("name") or item["baseType"]),
            "base": clean(item["baseType"]), "requirements": attributes(item, "requirements"),
            "properties": attributes(item, "properties"),
            "mods": [clean(m) for group in ("implicitMods", "explicitMods", "runeMods")
                     for m in item.get(group, [])],
            "dps": item.get("extended", {}).get("dps"), "price": listing.get("price"),
            "fee": listing.get("fee"), "raw": raw_item(item),
            "link": trade_url(league, query_id), "checked": timestamp(),
            "available": bool(listing.get("price"))}


def fetch_rows(ids, query_id, league, slot):
    query_id = checked_token(query_id, "query id")
    ids = [checked_token(ident, "listing id") for ident in ids]
    data = request_trade("fetch/" + ",".join(ids) + "?query=" + query_id)
    return [normalized(row, query_id, league, slot) for row in data["result"] if row]


def search(payload):
    slot = payload.get("slot") or "Weapon 1"
    if slot not in CATEGORY:
        raise ValueError("Unknown gear slot")
    action = payload.get("action", "search")
    if action == "refresh":
        ids = payload.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 10:
            raise ValueError("Provide between 1 and 10 listing IDs")
        query_id = checked_token(payload.get("queryId"), "query id")
        name = resolve_league(payload.get("league"), refresh=True)
        rows = fetch_rows(ids, query_id, quote(name, safe=""), slot)
        return {"rows": rows, "missing": [i for i in ids if i not in {r["id"] for r in rows}],
                "checked": timestamp(), "league": name}
    if action != "search":
        raise ValueError("Unknown trade action")
    if slot=="Weapon 1" and payload.get("preset")=="mixed":
        if payload.get("category","weapon.bow") != "weapon.bow":
            raise ValueError("Mixed search requires a bow")
        name = resolve_league(payload.get("league"))
        return {**mixed_bows(payload, quote(name, safe="")), "league": name}
    query = make_query(payload)
    limit = int(number(payload.get("limit"), 20, 1, 100))
    name = resolve_league(payload.get("league"))
    league = quote(name, safe="")
    result = request_trade("search/poe2/" + league, query)
    query_id = checked_token(result["id"], "query id")
    ids = result.get("result", [])[:limit]
    rows = []
    for index in range(0, len(ids), 10):
        time.sleep(1.2)
        rows.extend(fetch_rows(ids[index:index + 10], query_id, league, slot))
    return {"queryId": query_id, "query": query, "link": trade_url(league, query_id),
            "rows": rows, "total": result["total"], "checked": timestamp(), "league": name}


def mixed_bows(payload, league):
    """Blend ordered shortlists. Each listing retains its original query for rechecks."""
    limit=int(number(payload.get("limit"),20,1,100))
    seen=set()
    rows=[]
    searches=[]
    groups=[]
    slot="Weapon 1"

    def add_group(preset,label,minimum=None):
        if groups:time.sleep(1.3)
        params=dict(payload,preset=preset)
        if minimum:params["minDps"]=minimum
        result=request_trade("search/poe2/"+league,make_query(params))
        qid=checked_token(result["id"],"query id")
        groups.append((qid,list(result.get("result",[]))))
        searches.append(dict(label=label,link=trade_url(league,qid),count=0,total=result["total"]))

    def take(index,n):
        qid,queue=groups[index]
        ids=[]
        while queue and len(ids)<min(n,limit-len(rows)):
            item=queue.pop(0)
            if item not in seen:
                seen.add(item)
                ids.append(item)
        if ids:
            time.sleep(1.3)
            for row in fetch_rows(ids,qid,league,slot):
                row["source"]=searches[index]["label"]
                searches[index]["count"]+=1
                rows.append(row)

    add_group("dps","Weapon DPS")
    take(0,min(10,max(1,limit//5)))
    if rows and len(rows)<limit:
        # Only the modifier lane has an automatic floor. Other lanes retain the user's filters.
        floor=number(payload.get("minDps"),None,0,100000)
        if floor is None:
            floor=round(.75*min(row.get("dps") or 0 for row in rows)/5)*5
        add_group("deadeye",f"Rod modifiers · {floor:g}+ DPS",floor)
        take(1,min(10,max(1,limit*2//5)))
        for preset,label in (("gem","Projectile levels"),("elemental","Elemental attacks")):
            if len(rows)>=limit:break
            add_group(preset,label)
            take(len(groups)-1,min(10,max(1,limit//5)))
        while len(rows)<limit and any(q for _,q in groups):
            for i in (1,0,1,2,3):
                if i<len(groups) and len(rows)<limit:take(i,10)
    return dict(rows=rows,searches=searches,total=len(rows),link=searches[0]["link"],checked=timestamp())
