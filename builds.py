"""Import, inspect, and export Path of Building Community builds for PoE2."""

import argparse
import base64
import binascii
import json
from pathlib import Path
import re
import sys
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
import zlib


EXAMPLES_DIR = Path(__file__).resolve().parent / "examples"
MAX_INPUT = 24 * 1024 * 1024
MAX_XML = 16 * 1024 * 1024
SAVED_STATS = (
    "Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion",
    "FireResist", "ColdResist", "LightningResist", "ChaosResist",
    "TotalEHP", "AverageHit", "CombinedDPS", "FullDPS",
)


def examples():
    return json.loads((EXAMPLES_DIR / "index.json").read_text(encoding="utf-8"))


class _BuildTree(ET.TreeBuilder):
    def doctype(self, name, public_id, system_id):
        raise ValueError("Path of Building exports do not use a document type declaration.")


def parse_build(xml: bytes) -> ET.Element:
    """Return the root of a validated PoE2 build without changing its XML bytes."""
    if len(xml) > MAX_XML:
        raise ValueError("Path of Building XML exceeds 16 MiB.")
    try:
        root = ET.fromstring(xml, parser=ET.XMLParser(target=_BuildTree()))
    except (ET.ParseError, LookupError) as error:
        raise ValueError(f"Invalid Path of Building XML ({error}).") from error
    if root.tag != "PathOfBuilding2" or root.find("Build") is None:
        raise ValueError("Expected a Path of Building Community PoE2 export (PathOfBuilding2).")
    return root


def encode_build(xml: bytes) -> str:
    """Create a share code for Import/Export Build in Path of Building."""
    parse_build(xml)
    return base64.urlsafe_b64encode(zlib.compress(xml)).decode("ascii")


def _decode_input(data: bytes) -> bytes:
    if len(data) > MAX_INPUT:
        raise ValueError("Build input exceeds 24 MiB.")
    if data.lstrip().startswith((b"<", b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
        # An optional UTF-8 BOM may also precede a plain-text share code.
        if not data.startswith(b"\xef\xbb\xbf") or data[3:].lstrip().startswith(b"<"):
            return data
        data = data[3:]

    code = b"".join(data.split())
    compressed = code + b"=" * (-len(code) % 4)
    try:
        decompressor = zlib.decompressobj()
        xml = decompressor.decompress(base64.b64decode(compressed, altchars=b"-_", validate=True), MAX_XML + 1)
    except (binascii.Error, zlib.error) as error:
        raise ValueError("Invalid Path of Building share code.") from error
    if len(xml) > MAX_XML:
        raise ValueError("Path of Building XML exceeds 16 MiB.")
    if not decompressor.eof or decompressor.unused_data:
        raise ValueError("Incomplete or invalid Path of Building share code.")
    return xml


def _read_file(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(MAX_INPUT + 1)


def _read_link(source: str) -> bytes:
    url = urlsplit(source)
    is_pobb = url.scheme == "https" and url.netloc in {"pobb.in", "www.pobb.in"}
    match = re.fullmatch(r"/([\w-]+)(?:/raw)?/?", url.path, flags=re.ASCII)
    if not is_pobb or not match:
        raise ValueError("Use an HTTPS pobb.in share link, or download a PoB code and import it locally.")
    request = Request(f"https://pobb.in/{match[1]}/raw", headers={"User-Agent": "PoE2-Build-Assistant/1.0"})
    try:
        with urlopen(request, timeout=15) as response:
            return response.read(MAX_INPUT + 1)
    except (URLError, TimeoutError) as error:
        raise ValueError(f"Couldn't retrieve the pobb.in build ({error}). Paste the share code or use a local file.") from error


def load_build(source: str | Path) -> tuple[bytes, ET.Element]:
    """Load a local path, share code, HTTPS pobb.in link, example slug, or stdin ('-')."""
    if isinstance(source, Path):
        data = _read_file(source)
    elif source == "-":
        data = sys.stdin.buffer.read(MAX_INPUT + 1)
    elif source.startswith(("https://", "http://")):
        data = _read_link(source)
    elif not source.lstrip().startswith("<") and len(source) < 260 and Path(source).is_file():
        data = _read_file(Path(source))
    elif len(source) < 80 and any(source == example["id"] for example in examples()):
        data = _read_file(EXAMPLES_DIR / f"{source}.xml")
    elif source.lower().endswith((".xml", ".txt", ".pob", ".build")):
        data = _read_file(Path(source))
    else:
        data = source.encode("utf-8")
    xml = _decode_input(data)
    return xml, parse_build(xml)


def _selected(section, tag, key, *, indexed=False):
    if section is None:
        return None
    sets = section.findall(tag)
    if not sets:
        return None
    selection = section.get(key)
    if indexed and selection and selection.isdecimal():
        index = int(selection) - 1
        return sets[index] if 0 <= index < len(sets) else sets[0]
    return next((entry for entry in sets if entry.get("id") == selection), sets[0])


def clear_stats(root):
    """Prevent a trial save from advertising the baseline's cached numbers."""
    build = root.find("Build")
    for child in list(build):
        if child.tag in ("PlayerStat", "MinionStat", "FullDPSSkill"):
            build.remove(child)


def summarize_build(root: ET.Element) -> dict:
    """Read the active sets and cached PoB stats without running the calculator."""
    build = root.find("Build")
    tree = root.find("Tree")
    spec = _selected(tree, "Spec", "activeSpec", indexed=True)
    skills = root.find("Skills")
    skill_set = _selected(skills, "SkillSet", "activeSkillSet")
    if skill_set is None:
        skill_set = skills
    groups = []
    available = skill_set.findall("Skill") if skill_set is not None else []
    for index, group in enumerate((g for g in available if g.get("removed") != "true"), 1):
        groups.append({
            "id": index,
            "set1": group.get("set1", "true") != "false",
            "set2": group.get("set2", "true") != "false",
            "label": group.get("label", ""),
            "enabled": group.get("enabled", "true") != "false",
            "gems": [{
                "name": gem.get("nameSpec") or gem.get("skillId") or gem.get("gemId"),
                "level": gem.get("level"),
                "quality": gem.get("quality"),
                "enabled": gem.get("enabled", "true") != "false",
            } for gem in group.findall("Gem")],
        })

    items = root.find("Items")
    item_set = _selected(items, "ItemSet", "activeItemSet")
    if item_set is None:
        item_set = items
    item_text = {item.get("id"): (item.text or "").strip() for item in root.findall("Items/Item")}
    equipment = {}
    for slot in item_set.findall("Slot") if item_set is not None else []:
        lines = item_text.get(slot.get("itemId"), "").splitlines()
        if lines and slot.get("name"):
            equipment[slot.get("name")] = " / ".join(lines[1:3] if lines[0].startswith("Rarity:") else lines[:1])

    config = _selected(root.find("Config"), "ConfigSet", "activeConfigSet")
    stats = {line.get("stat"): line.get("value") for line in build.findall("PlayerStat")}
    return {
        "main_group": build.get("mainSocketGroup"),
        "weapon_set": item_set.get("weaponSet", items.get("weaponSet", "1")) if item_set is not None else None,
        "class": build.get("className"),
        "ascendancy": build.get("ascendClassName"),
        "level": build.get("level"),
        "tree_version": spec.get("treeVersion", "").replace("_", ".") if spec is not None else None,
        "tree": spec.get("title") if spec is not None else None,
        "allocated_nodes": len([node for node in spec.get("nodes", "").split(",") if node.strip()]) if spec is not None else 0,
        "item_set": item_set.get("title") if item_set is not None else None,
        "skill_set": skill_set.get("title") if skill_set is not None else None,
        "config_set": config.get("title") if config is not None else None,
        "equipment": equipment,
        "skill_groups": groups,
        "saved_stats": {name: stats[name] for name in SAVED_STATS if name in stats},
    }


def _list_examples(args):
    for example in examples():
        print(f"{example['id']}  {example['name']} by {example['author']} (tree {example['tree_version']})")
        print(f"  {example['notes']}")


def _write_output(path: Path, data: bytes):
    # Exclusive creation protects existing PoB saves and makes concurrent exports safe.
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)


def _import_build(args):
    xml, _ = load_build(args.source)
    if args.output is None:
        sys.stdout.buffer.write(xml)
    else:
        _write_output(args.output, xml)
        print(f"Saved PoE2 build XML to {args.output}")


def _export_build(args):
    xml, _ = load_build(args.source)
    code = encode_build(xml)
    if args.output is None:
        print(code)
    else:
        _write_output(args.output, (code + "\n").encode("ascii"))
        print(f"Saved PoE2 share code to {args.output}")


def _print_summary(args):
    _, root = load_build(args.source)
    summary = summarize_build(root)
    if args.json:
        print(json.dumps(summary, indent=2))
        return

    character = " ".join(summary[field] for field in ("class", "ascendancy") if summary[field])
    print(f"Level {summary['level'] or '?'} {character}")
    version = summary["tree_version"] or "unknown"
    title = f" ({summary['tree']})" if summary["tree"] else ""
    print(f"Passive tree {version}{title}, {summary['allocated_nodes']} allocated node IDs")
    for key, label in (("item_set", "Item set"), ("skill_set", "Skill set"), ("config_set", "Configuration")):
        if summary[key]:
            print(f"{label}  {summary[key]}")
    if summary["equipment"]:
        print("\nEquipped items")
        for slot, item in summary["equipment"].items():
            print(f"  {slot}  {item}")
    if summary["skill_groups"]:
        print("\nSkill groups")
        for group in summary["skill_groups"]:
            gems = ", ".join(gem["name"] for gem in group["gems"] if gem["name"] and gem["enabled"])
            disabled = " (disabled)" if not group["enabled"] else ""
            print(f"  [{group['id']}] {group['label'] or 'Gem group'}{disabled}  {gems}")
    if summary["saved_stats"]:
        print("\nStats saved by Path of Building under the export's active configuration")
        for stat, value in summary["saved_stats"].items():
            print(f"  {stat}  {value}")


def register(subparsers):
    subparsers.add_parser("examples", help="List bundled PoE2 examples and their sources").set_defaults(run=_list_examples)
    for command, handler, help_text in (
        ("import-build", _import_build, "Decode a build to Path of Building XML"),
        ("export-build", _export_build, "Encode a build as a Path of Building share code"),
        ("build-summary", _print_summary, "Inspect the active tree, gear, gems, and saved stats"),
    ):
        parser = subparsers.add_parser(command, help=help_text)
        parser.add_argument("source", help="Example ID, XML/code file, share code, HTTPS pobb.in link, or '-' for stdin")
        if command == "build-summary":
            parser.add_argument("--json", action="store_true", help="Print a machine-readable summary")
        else:
            parser.add_argument("-o", "--output", type=Path, help="Write to a new file instead of stdout")
        parser.set_defaults(run=handler)
