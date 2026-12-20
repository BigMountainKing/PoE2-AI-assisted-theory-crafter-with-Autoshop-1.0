"""Make an equipment change in a separate PoB XML file and compare builds."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import builds
import engine


def active_slots(root):
    items = root.find("Items")
    if items is None:
        raise ValueError("The build has no Items section.")
    sets = items.findall("ItemSet")
    active_id = items.get("activeItemSet")
    if sets:
        selected = next((s for s in sets if s.get("id") == (active_id or "1")), sets[0])
    else:
        selected = items
    return items, {s.get("name"): s for s in selected.findall("Slot")}


def item_label(item):
    lines = (item.text or "").strip().splitlines()
    return next((line.strip() for line in lines if line.strip() and ":" not in line), "(unnamed)")


def loadout(args):
    _, root = builds.load_build(args.source)
    items, slots = active_slots(root)
    by_id = {i.get("id"): i for i in items.findall("Item")}
    if args.slot:
        if args.slot not in slots:
            raise ValueError(f"Unknown slot {args.slot!r}. Available: {', '.join(slots)}")
        item = by_id.get(slots[args.slot].get("itemId"))
        print((item.text or "").strip() if item is not None else "(empty)")
        return
    for name, slot in slots.items():
        if slot.get("itemId", "0") != "0":
            item = by_id.get(slot.get("itemId"))
            print(f"{name}: {item_label(item) if item is not None else '(unknown)'}")


def variant(args):
    _, root = builds.load_build(args.source)
    items, slots = active_slots(root)
    slot = slots.get(args.slot)
    if slot is None:
        raise ValueError(f"Unknown slot {args.slot!r}. Available: {', '.join(slots)}")
    item_id = "0"
    if args.item:
        raw = args.item.read_text(encoding="utf-8-sig").strip()
        if not raw or not any(line.startswith("Rarity: ") for line in raw.splitlines()):
            raise ValueError("Expected an English PoB or in-game item tooltip with a Rarity line.")
        item_id = str(1 + max((int(i.attrib["id"]) for i in items.findall("Item")), default=0))
        ET.SubElement(items, "Item", id=item_id).text = "\n" + raw + "\n"
    slot.set("itemId", item_id)
    slot.attrib.pop("itemPbURL", None)
    # Numbers serialized in the original file describe the old equipment.
    builds.clear_stats(root)
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as output:
        output.write(xml)
    print(f"Wrote {args.output} with {args.slot} {'replaced' if args.item else 'empty'}.")


def saved_stats(root):
    stats = {}
    for stat in root.findall("Build/PlayerStat"):
        try:
            stats[stat.attrib["stat"]] = float(stat.attrib["value"])
        except (KeyError, ValueError):
            continue
    if not stats:
        raise ValueError("No saved player stats. Calculate and save the build in PoB first.")
    return stats


def print_comparison(before, after, requested):
    names = requested or sorted(before.keys() & after.keys())
    if requested:
        missing = [n for n in names if n not in before or n not in after]
        if missing:
            raise ValueError("Stat unavailable in one or both builds: " + ", ".join(missing))
    print(f"{'Stat':<27} {'Baseline':>15} {'Variant':>15} {'Change':>15}")
    changed = False
    for name in names:
        a, b = before[name], after[name]
        if a != b or requested:
            values = (f"{a:,.5f}", f"{b:,.5f}", f"{b-a:+,.5f}")
            print(f"{name:<27} " + " ".join(f"{v.rstrip('0').rstrip('.'):>15}" for v in values))
            changed = True
    if not changed:
        print("No differences among the shared numeric stats.")


def compare(args):
    original = builds.load_build(args.baseline)
    modified = builds.load_build(args.variant)
    if args.saved:
        baseline, variant_stats = saved_stats(original[1]), saved_stats(modified[1])
        if not args.json:
            print("Comparing player stats saved by PoB.")
    else:
        baseline = engine.calculate_xml(original[0])
        variant_stats = engine.calculate_xml(modified[0])
        if not args.json:
            print("Compared both builds with the installed PoB engine.")
    if args.json:
        names = args.stat or sorted(baseline.keys() & variant_stats.keys())
        if any(k not in baseline or k not in variant_stats for k in names):
            raise ValueError("Stat unavailable in one or both builds.")
        print(json.dumps({"source":"saved" if args.saved else "calculated", "stats":{
            k:{"before":baseline[k],"after":variant_stats[k],"delta":variant_stats[k]-baseline[k]}
            for k in names if args.stat or baseline[k]!=variant_stats[k]}}, indent=2))
        return
    print_comparison(baseline, variant_stats, args.stat)


def register(commands):
    show = commands.add_parser("loadout", help="Show gear equipped in the active item set")
    show.add_argument("source")
    show.add_argument("--slot", help="Print the complete item tooltip in one slot")
    show.set_defaults(run=loadout)
    change = commands.add_parser("variant", help="Create a build XML with one equipment change")
    change.add_argument("source")
    change.add_argument("--slot", required=True, help='PoB slot name, e.g. "Ring 1"')
    options = change.add_mutually_exclusive_group(required=True)
    options.add_argument("--item", type=Path, help="File containing an English item tooltip")
    options.add_argument("--unequip", action="store_true")
    change.add_argument("-o", "--output", required=True, type=Path, help="New XML file")
    change.set_defaults(run=variant)
    diff = commands.add_parser("compare", help="Compare numeric player stats across two builds")
    diff.add_argument("baseline")
    diff.add_argument("variant")
    diff.add_argument("--stat", action="append", help="Show this PoB stat, repeatable")
    diff.add_argument("--saved", action="store_true", help="Compare saved stats without recalculating")
    diff.add_argument("--json", action="store_true", help="Print differences as JSON")
    diff.set_defaults(run=compare)
