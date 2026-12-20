"""Rebuild the standalone Stormweaver guide from its editable sources."""

import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import builds
import engine


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "guide"
OUTPUT = ROOT / "work" / "stormweaver.html"
SOURCES = [
    ("Caliath • original build and 1.0 discussion", "https://www.reddit.com/r/pathofexile2builds/comments/1yi9w5x/10_ember_fusillade_firestorm_living_bomb_and_orb/"),
    ("Caliath • archived PoB with ten progression trees", "https://pobb.in/X3HMlmA71pA5"),
    ("Grinding Gear Games • 1.0 release notes", "https://pathofexile2.com/news/683"),
    ("PoE2DB • searchable 1.0 changes and addenda", "https://poe2db.tw/us/Version_1.0.0"),
    ("PoE2DB • Ember Fusillade", "https://poe2db.tw/us/Ember_Fusillade"),
    ("PoE2DB • Orb of Storms", "https://poe2db.tw/us/Orb_of_Storms"),
    ("PoE2DB • Firestorm", "https://poe2db.tw/us/Firestorm"),
    ("PoE2DB • Living Bomb", "https://poe2db.tw/us/Living_Bomb"),
    ("PoE2DB • Unleash support", "https://poe2db.tw/us/Unleash"),
    ("PoE2DB • Stormweaver ascendancy", "https://poe2db.tw/us/Stormweaver"),
    (f"Path of Building Community • PoE 2 v{engine.VERSION}", engine.RELEASE_URL),
]


def ring_comparison(reference):
    rows = []
    options = [
        ("10", "Dream Fragments", "Reference roll: 18% increased maximum mana, 44% mana regeneration, and immunity to chill and freeze."),
        ("34", "Pain Loop · Topaz Ring", "Reference rare: +189 mana, 18% cast speed and 79% increased mana regeneration. Recheck freeze protection after this swap."),
        ("46", "Resistance Pearl Ring", "Early-map crafted reference: 17% increased fire damage, 25% each to cold and lightning resistance, and 15% chaos resistance."),
    ]
    for item_id, name, note in options:
        _, root = builds.load_build(reference)
        build = root.find("Build")
        groups = root.findall("./Skills/SkillSet[@id='9']/Skill")
        firestorm = next((i for i, g in enumerate(groups, 1) if g.find("Gem") is not None and g.find("Gem").get("nameSpec") == "Firestorm"), None)
        if not firestorm or root.find(f"./Items/Item[@id='{item_id}']") is None:
            raise ValueError("This optional benchmark requires the specific archived Stormweaver example.")
        build.set("mainSocketGroup", str(firestorm))
        for node in list(build):
            if node.tag in ("PlayerStat", "MinionStat", "FullDPSSkill"):
                build.remove(node)
        cfg = root.find("./Config/ConfigSet[@id='9']")
        ET.SubElement(cfg, "Input", name="enemyIsBoss", string="Pinnacle")
        root.find("./Items/ItemSet[@id='9']/Slot[@name='Ring 2']").set("itemId", item_id)
        xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        stats = engine.calculate_xml(xml)
        rows.append(dict(name=name, note=note, hit=round(stats.get("AverageHit", stats.get("AverageDamage",0))), mana=stats["Mana"],
                         life=stats["Life"], energyShield=stats["EnergyShield"], xml=xml.decode()))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="Archived Stormweaver XML to embed and benchmark locally")
    reference = parser.parse_args().reference
    late = json.loads((SOURCE / "guide-late.json").read_text(encoding="utf-8-sig"))
    campaign = json.loads((SOURCE / "guide-campaign.json").read_text(encoding="utf-8-sig"))
    OUTPUT.parent.mkdir(exist_ok=True)
    _, progression = builds.load_build(SOURCE / "progression.xml")
    routes = []
    for index, spec in enumerate(progression.findall("Tree/Spec"), 1):
        progression.find("Tree").set("activeSpec", str(index))
        xml = ET.tostring(progression, encoding="utf-8")
        routes.append(dict(title=spec.get("title"), code=builds.encode_build(xml)))
    sources = {url: name for name, url in SOURCES}
    for source in late["sources"]:
        sources.setdefault(source["url"], source["name"])
    data = dict(stages=campaign + late["stages"], slots=late["slots"], decisions=late["decisions"],
                sources=[dict(name=n, url=u) for u, n in sources.items()],
                bench=ring_comparison(reference) if reference else [],
                pobCode=builds.encode_build(builds.load_build(reference)[0]) if reference else "",
                routes=routes)
    template = (SOURCE / "guide-template.html").read_text(encoding="utf-8")
    if template.count("__GUIDE_DATA__") != 1:
        raise ValueError("Expected one guide data placeholder.")
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    OUTPUT.write_text(template.replace("__GUIDE_DATA__", payload), encoding="utf-8")
    print(OUTPUT)
    for row in data["bench"]:
        print(row["name"], row["hit"], row["mana"])


if __name__ == "__main__":
    main()
