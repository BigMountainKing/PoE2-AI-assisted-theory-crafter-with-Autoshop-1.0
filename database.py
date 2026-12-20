"""Look up item cards through PoE2DB and search the local snapshots."""

from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen


SOURCE = "https://poe2db.tw/us/"
DATA_DIR = Path(__file__).resolve().parent / "data" / "poe2db"
MOD_TYPES = {
    "implicitMod": "implicit",
    "explicitMod": "explicit",
    "craftedMod": "crafted",
    "enchantMod": "enchant",
    "runeMod": "rune",
}
FIELDS = ("itemName", "property", "requirements", *MOD_TYPES)


class ItemCard(HTMLParser):
    """Extract fields only from the primary item card."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.card_depth = 0
        self.field_depth = 0
        self.field = None
        self.chunks = []
        self.fields = {field: [] for field in FIELDS}
        self.kind = ""
        self.finished = False

    def handle_starttag(self, tag, attrs):
        if self.finished:
            return
        if tag == "br" and self.field:
            self.chunks.append(" ")
        if tag != "div":
            return
        self.depth += 1
        classes = dict(attrs).get("class", "").split()
        if "newItemPopup" in classes and not self.card_depth:
            self.card_depth = self.depth
            self.kind = next(
                (name.removesuffix("Popup") for name in classes if name != "newItemPopup" and name.endswith("Popup")),
                "",
            )
        if self.card_depth and not self.field:
            self.field = next((field for field in FIELDS if field in classes), None)
            if self.field:
                self.field_depth = self.depth
                self.chunks = []

    def handle_endtag(self, tag):
        if tag != "div" or self.finished:
            return
        if self.field and self.depth == self.field_depth:
            value = " ".join("".join(self.chunks).split())
            if value:
                self.fields[self.field].append(value)
            self.field = None
        if self.card_depth and self.depth == self.card_depth:
            self.finished = True
        self.depth -= 1

    def handle_data(self, data):
        if self.field:
            self.chunks.append(data)


def slug_for(name):
    value = name.strip()
    if value.startswith(SOURCE):
        value = unquote(urlsplit(value).path[len("/us/"):])
    value = "_".join(value.replace("'", "").replace("’", "").split())
    if not re.fullmatch(r"[\w-]+", value):
        raise ValueError("Use a PoE2DB item name, slug, or English item page URL.")
    return value


def item_url(slug):
    return SOURCE + quote(slug, safe="")


def parse_item(page, slug):
    card = ItemCard()
    card.feed(page)
    card.close()
    names = card.fields["itemName"]
    if not card.finished or not names:
        raise ValueError("PoE2DB did not return a recognizable item card.")
    name, *base_types = names
    base = base_types[0] if base_types else name
    properties = card.fields["property"]
    item_class = properties.pop(0) if properties and ":" not in properties[0] else ""
    return {
        "name": name,
        "base_type": base,
        "item_class": item_class,
        "rarity": card.kind,
        "properties": properties,
        "requirements": card.fields["requirements"],
        "modifiers": [
            {"type": kind, "text": value}
            for field, kind in MOD_TYPES.items()
            for value in card.fields[field]
        ],
        "slug": slug,
        "source": item_url(slug),
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def fetch_item(slug):
    try:
        return request_item(slug)
    except HTTPError as error:
        if error.code != 404:
            raise
    # The site's paths are case-sensitive. Common joiners stay lowercase in item names.
    joiners = {"a", "an", "and", "as", "at", "for", "in", "of", "on", "the", "to", "with"}
    parts = slug.split("_")
    capitalized = "_".join(
        word.lower() if index and word.casefold() in joiners else word.capitalize()
        for index, word in enumerate(parts)
    )
    if capitalized != slug:
        try:
            return request_item(capitalized)
        except HTTPError as error:
            if error.code != 404:
                raise
    raise ValueError(f"No PoE2DB page found for {slug.replace('_', ' ')}.")


def request_item(slug):
    request = Request(
        item_url(slug),
        headers={"User-Agent": "PoE2Workspace/1.0 (personal item reference cache)", "Accept": "text/html"},
    )
    with urlopen(request, timeout=20) as response:
        canonical_url = response.geturl()
        if not canonical_url.startswith(SOURCE):
            raise ValueError("PoE2DB redirected outside its English item pages.")
        canonical_slug = slug_for(canonical_url)
        page = response.read(8_000_001)
        if len(page) > 8_000_000:
            raise ValueError("PoE2DB returned an item page larger than 8 MB.")
        return parse_item(page.decode(response.headers.get_content_charset("utf-8")), canonical_slug)


def search_text(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold().replace("'", "").replace("’", "")))


def cache_path(slug):
    return DATA_DIR / "cache" / f"item-{slug.casefold()}.json"


def load_local_items():
    records = {}
    seed_path = DATA_DIR / "items.json"
    if seed_path.is_file():
        for record in json.loads(seed_path.read_text(encoding="utf-8")):
            records[record["slug"].casefold()] = record
    for path in sorted((DATA_DIR / "cache").glob("item-*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        records[record["slug"].casefold()] = record
    return list(records.values())


def save_item(record, requested_slug):
    path = cache_path(requested_slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(record, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def print_json(value):
    print(json.dumps(value, ensure_ascii=getattr(sys.stdout, "encoding", None) != "utf-8", indent=2))


def item_title(record):
    name, base = record["name"], record["base_type"]
    return f"{name} ({base})" if base != name else name


def print_item(record):
    print(item_title(record))
    print(" · ".join(value for value in (record["rarity"], record["item_class"]) if value))
    for line in record["properties"] + record["requirements"]:
        print(line)
    for modifier in record["modifiers"]:
        print(f"  {modifier['type'].capitalize()}: {modifier['text']}")
    print(f"PoE2DB — {record['source']} (retrieved {record['retrieved_at'][:10]})")


def show_item(args):
    slug = slug_for(args.item)
    path = cache_path(slug)
    if path.is_file():
        local = json.loads(path.read_text(encoding="utf-8"))
    else:
        local = next(
            (record for record in load_local_items() if record["slug"].casefold() == slug.casefold()),
            None,
        )
    record = local
    if args.refresh or (record is None and not args.offline):
        try:
            record = fetch_item(slug)
        except (OSError, ValueError) as error:
            if local is None:
                raise
            print(f"PoE2DB refresh failed ({error}). Showing the saved snapshot.", file=sys.stderr)
        else:
            save_item(record, slug)
    if record is None:
        raise ValueError(f"No saved item for {args.item!r}. A live lookup can add it to the cache.")
    (print_json if args.json else print_item)(record)


def find_items(args):
    query = search_text(args.query)
    if not query or args.limit < 1:
        raise ValueError("Provide a searchable query and a positive result limit.")
    keywords = query.split()

    def matches_query(value):
        searchable = search_text(value)
        return all(word in searchable for word in keywords)

    matches = []
    for record in load_local_items():
        values = {
            "name": record["name"],
            "base": record["base_type"],
        }
        mods = [modifier["text"] for modifier in record["modifiers"]]
        if args.field == "all":
            fields = (*values.values(), record["item_class"], record["rarity"], *record["properties"], *mods)
            match = matches_query(" ".join(fields))
        elif args.field == "mod":
            match = any(matches_query(modifier) for modifier in mods)
        else:
            match = matches_query(values[args.field])
        if match:
            matches.append(record)
    matches.sort(key=lambda record: (search_text(record["name"]) != query, record["name"].casefold()))
    matches = matches[:args.limit]
    if args.json:
        print_json(matches)
    elif not matches:
        print("No matches in the local PoE2DB snapshots.")
    else:
        for record in matches:
            print(f"{item_title(record)} — {record['source']}")
            if args.field == "mod":
                for modifier in record["modifiers"]:
                    if matches_query(modifier["text"]):
                        print(f"  {modifier['text']}")


def register(subparsers):
    parser = subparsers.add_parser("db", help="Look up PoE2DB items and search saved modifiers")
    commands = parser.add_subparsers(dest="db_command", required=True)
    item = commands.add_parser("item", help="Show an item card by name, slug, or PoE2DB URL")
    item.add_argument("item")
    mode = item.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Only use saved snapshots")
    mode.add_argument("--refresh", action="store_true", help="Fetch a fresh snapshot")
    item.add_argument("--json", action="store_true", help="Print a JSON record")
    item.set_defaults(run=show_item)

    search = commands.add_parser("search", help="Search local item snapshots without a network request")
    search.add_argument("query")
    search.add_argument("--field", choices=("all", "name", "base", "mod"), default="all")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--json", action="store_true", help="Print results as JSON")
    search.set_defaults(run=find_items)
