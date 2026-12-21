"""JSON entry point for PoE2 item searches, PoB links and local ranking files."""
import base64
import gzip
import json
from pathlib import Path

from . import sync, trade


def _pob_link(payload):
    """TradeQueryRequests:SearchWithURL encodes the league and sets its own sort."""
    if payload["preset"] == "mixed":
        raise ValueError("Mixed bow searches require several queries. Choose one preset for a PoB URL.")
    query = trade.make_query(payload)["query"]
    raw = json.dumps(query, separators=(",", ":"), ensure_ascii=False).encode()
    token = base64.urlsafe_b64encode(gzip.compress(raw, mtime=0)).decode("ascii")
    weighted = any(group["type"] == "weight" for group in query["stats"])
    return {
        "url": f"https://www.pathofexile.com/trade2/search/poe2/{payload['league']}/{token}",
        "sort": {"statgroup.0": "desc"} if weighted else {"price": "asc"},
        "searched": False,
    }


def _save_candidates(path, rows, payload):
    """Only available, priced listings in the requested currency can enter rank."""
    candidates = []
    seen = set()
    for row in rows:
        price = row.get("price")
        if not row.get("available") or not isinstance(price, dict) or price.get("currency") != payload["currency"]:
            continue
        amount = price.get("amount")
        if type(amount) not in (int, float) or not 0 < amount <= payload["price"]:
            continue
        ident = trade.checked_token(row.get("id"), "listing id")
        if ident in seen:
            continue
        if not isinstance(row.get("raw"), str) or not row["raw"].strip():
            raise ValueError("Missing item text for ranking.")
        seen.add(ident)
        candidates.append(dict(row, league=payload["league"]))
    if not candidates:
        return 0
    data = json.dumps(candidates, ensure_ascii=False, allow_nan=False).encode()
    if len(candidates) > 100 or len(data) > 2_000_000:
        raise ValueError("Candidate list exceeds rank's limits. Reduce --limit.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as out:
        out.write(data)
    return len(candidates)


def _run(args):
    if args.output and (args.status or args.pob_url):
        raise ValueError("--output requires a listing search.")
    if not args.status:
        if not args.slot or args.price is None or not 0 < args.price <= 100000:
            raise ValueError("Supply --slot and a positive --price up to 100000.")
        if not 1 <= args.limit <= 100:
            raise ValueError("--limit must be between 1 and 100.")
        if args.output and args.output.exists():
            raise ValueError("Output already exists. Choose a new file.")
    league = trade.resolve_league(args.league)
    result = {"game": "PoE2", "league": league}
    if args.status:
        mode = sync.trade_mode()
        result.update(mode=mode, searched=False)
        if mode == "pob":
            result["session"] = sync.pob_status()
    else:
        payload = {k: v for k, v in vars(args).items() if v is not None and
                   k not in {"command", "run", "status", "pob_url", "output"}}
        payload["league"] = league
        if args.pob_url:
            result.update(_pob_link(payload))
        else:
            result.update(trade.search(payload))
            result.update(league=league, mode=sync.trade_mode(), searched=True)
            if args.output:
                result["saved"] = _save_candidates(args.output, result["rows"], payload)
                result["output"] = str(args.output) if result["saved"] else None
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


def register(commands):
    parser = commands.add_parser("pob-trade", help="Search PoE2 listings or check PoB access. Outputs JSON.")
    parser.set_defaults(run=_run)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="Check mode and session without searching listings.")
    mode.add_argument("--pob-url", action="store_true", help="Create a Price Item URL for PoB without searching.")
    parser.add_argument("--league", help="Defaults to the current PoE2 league.")
    parser.add_argument("--slot", choices=trade.CATEGORY, help="Required for searches and URLs.")
    parser.add_argument("--price", type=float, help="Maximum price per listing. Required for searches and URLs.")
    parser.add_argument("--currency", choices=("exalted", "divine", "chaos", "regal", "alchemy"), default="exalted")
    parser.add_argument("--limit", type=int, default=10, help="Fetch 1–100 listings. Default 10.")
    parser.add_argument("--category", help="Override the weapon or offhand category, e.g. weapon.wand.")
    parser.add_argument("--base", help="Exact English base type.")
    parser.add_argument("--preset", default="cheap", choices=("cheap", "dps", "physical", "mixed", "deadeye",
                        "swift", "elemental", "gem", "extra", "rod", "fast", "defence", "life", "resist"))
    parser.add_argument("--level", type=int, help="Maximum required level.")
    parser.add_argument("--min-level", dest="minLevel", type=int, help="Minimum required level.")
    parser.add_argument("--min-dps", dest="minDps", type=float)
    parser.add_argument("--chaos-res", dest="chaosRes", type=float, help="Minimum chaos resistance.")
    for name in ("life", "resist", "move"):
        parser.add_argument("--" + name, type=float, help=f"Minimum {name}.")
    for name in ("str", "dex", "int"):
        parser.add_argument("--" + name, type=int, help=f"Maximum required {name}.")
    parser.add_argument("--output", "-o", type=Path, help="Write matching priced candidates to a new rank JSON file.")
