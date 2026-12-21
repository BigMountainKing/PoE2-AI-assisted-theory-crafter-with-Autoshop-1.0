"""Select one player build, keep a local snapshot and review the active PoB setup."""
import hashlib
import re

import builds
from . import model


IMPORT = ("In PoB 2, open Import/Export Build. Select your league and "
          "character, import both Passive Tree and Jewels and Items and Skills, then save as XML "
          "in vendor/pob/portable/Builds/ or work/builds/. You can also supply a PoB export or pobb.in link.")
FOLDERS = {"local": "work/builds", "portable": "vendor/pob/portable/Builds"}
METRICS = ("Life Mana EnergyShield Armour Evasion FireResist ColdResist LightningResist ChaosResist "
           "MissingFireResist MissingColdResist MissingLightningResist CombinedDPS TotalDPS AverageDamage "
           "Minion.CombinedDPS Minion.TotalDPS SpiritUnreserved Str Dex Int ReqStr ReqDex ReqInt").split()


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _choices():
    """Deduplicate byte-identical saves, including snapshots made on earlier runs."""
    fixtures = {_digest(p) for p in builds.EXAMPLES_DIR.glob("*.xml") if not p.is_symlink()}
    unique = {}
    for key, label in FOLDERS.items():
        directory = model.BUILD_DIRS[key]
        if directory.resolve() != directory.absolute():
            continue
        for path in sorted(directory.glob("*.xml")):
            if (path.is_symlink() or not path.is_file() or not path.name.isprintable()
                    or path.stat().st_size > builds.MAX_XML
                    or re.match(r"(?i)^(?:\.|settings$|spark$|(?:demo|example)(?:$|[-_ ]))", path.stem)):
                continue
            digest = _digest(path)
            if digest not in fixtures:
                unique.setdefault(digest, (f"{label}/{path.name}", path))
    return list(unique.values())


def _snapshot(xml):
    directory = model.BUILD_DIRS["local"]
    if directory.resolve() != directory.absolute():
        raise ValueError("Use a local work/builds folder without linked directories.")
    path = directory / f"first-{hashlib.sha256(xml).hexdigest()[:20]}.xml"
    try:
        builds._write_output(path, xml)
        created = True
    except FileExistsError:
        if path.is_symlink() or not path.is_file() or builds._read_file(path) != xml:
            raise ValueError("The snapshot path is occupied. Existing files were left unchanged.") from None
        created = False
    return f"{FOLDERS['local']}/{path.name}", created


def _impressions(meta, group, stats):
    hero = meta["className"] or "character"
    if meta["ascendancy"] and meta["ascendancy"] != "None":
        hero += " / " + meta["ascendancy"]
    notes = [f"Level {meta['level']} {hero}. PoB selected {group['name']} (group {group['id']}) "
             f"on weapon set {meta['weaponSet']} with {len(group['links'])} enabled support links."]
    for key, label in (("Minion.CombinedDPS", "minion DPS"), ("Minion.TotalDPS", "minion DPS"),
                       ("CombinedDPS", "combined DPS"), ("TotalDPS", "DPS"), ("AverageDamage", "average damage")):
        if stats.get(key, 0) > 0:
            notes.append(f"PoB estimates {stats[key]:,.0f} {label} for this group under the saved conditions.")
            break
    pools = [f"{stats[k]:,.0f} {name}" for k, name in (("Life", "life"), ("EnergyShield", "energy shield"),
             ("Armour", "armour"), ("Evasion", "evasion")) if stats.get(k, 0) > 0]
    if pools:
        notes.append("Defences include " + ", ".join(pools) + ".")
    gaps = []
    for element in ("Fire", "Cold", "Lightning"):
        key = element + "Resist"
        if key in stats and "Missing" + key in stats:
            gaps.append((stats["Missing" + key], element))
    if gaps and max(gaps)[0] > 0:
        gap, element = max(gaps)
        notes.append(f"Check {element.lower()} resistance first. PoB shows {stats[element+'Resist']:g}%, "
                     f"{gap:g} points below its configured cap.")
    return notes


def review(source=None):
    """Return a JSON-safe summary. Do not expose account metadata, notes, gear or share codes."""
    if source is None:
        choices = _choices()
        if len(choices) != 1:
            return dict(ready=False, choices=[label for label, _ in choices],
                        instructions="Choose one listed XML with -BuildSource." if choices else IMPORT)
        source = choices[0][1]
    xml, root = builds.load_build(source)
    request, meta = model.prepare(xml, boss="saved", secondary=0)
    group = next(g for g in meta["groups"] if g["id"] == meta["skill"])
    if group["name"] == "PoB default":
        return dict(ready=False, choices=[], instructions="No enabled skill in the active weapon set. " + IMPORT)
    snapshot, imported = _snapshot(xml)
    result = model.batch([request])[0]
    if result.get("error") or not result.get("stats"):
        raise ValueError("PoB could not calculate the selected skill. Check the active skill and equipment.")
    stats = {k: result["stats"][k] for k in METRICS if k in result["stats"]}
    summary = builds.summarize_build(root)
    warnings = []
    if summary["main_group"] != str(group["id"]):
        warnings.append("The saved skill was missing or disabled. Confirm this enabled group is your main skill.")
    if not summary["allocated_nodes"] or not meta["gear"]:
        warnings.append("Tree or equipment data is missing. Check both import steps before judging damage or defences.")
    for stat in ("Str", "Dex", "Int"):
        if stat in stats and stats[stat] < stats.get("Req" + stat, 0):
            warnings.append(f"{stat} is {stats['Req'+stat] - stats[stat]:g} below the requirement.")
    if stats.get("SpiritUnreserved", 0) < 0:
        warnings.append(f"Spirit is over-reserved by {-stats['SpiritUnreserved']:g}.")
    warnings.append("Check skill parts, triggers, enemy settings and campaign penalties against actual play.")
    return dict(ready=True, snapshot=snapshot, imported=imported, className=meta["className"],
                ascendancy=meta["ascendancy"], level=meta["level"], weaponSet=meta["weaponSet"],
                skill=group["id"], skillName=group["name"], version=meta["version"],
                groups=[dict(id=g["id"], name=g["name"]) for g in meta["groups"]],
                stats=stats, impressions=_impressions(meta, group, stats), warnings=warnings)
