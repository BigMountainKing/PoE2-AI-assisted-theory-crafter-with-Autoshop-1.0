"""Exercise dashboard logic without reading a player's saves or using the network."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import builds
import engine
from . import model


def example(name):
    return builds.load_build(name)[0]


class DashboardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.builds = self.root / "saves"
        self.builds.mkdir()
        self.home = self.root / "arena"
        self.enterContext(patch.object(model, "HOME", self.home))
        self.enterContext(patch.object(model, "BUILD_DIRS", {"local": self.builds}))

    def test_select_groups_and_optional_specialization(self):
        spell = example("spark")
        q, meta = model.prepare(spell, skill=2, secondary=1)
        self.assertEqual((meta["className"], meta["profile"]), ("Sorceress", "generic"))
        self.assertEqual((q["skill"], q["secondary"]), (2, 1))
        self.assertEqual([g["name"] for g in meta["groups"]], ["Spark", "Arc"])
        self.assertEqual(ET.fromstring(q["xml"]).find("Build").get("mainSocketGroup"), "2")
        self.assertNotIn("rod", q)
        with self.assertRaises(ValueError):
            model.prepare(spell, skill=3)
        q, meta = model.prepare(example("bow"))
        self.assertEqual(meta["profile"], "lightning")
        self.assertEqual((q["arrow"], q["rod"]), (1, 2))
        _, meta = model.prepare(example("bow"), secondary=0)
        self.assertEqual(meta["profile"], "generic")

    def test_config_overrides_are_specific_to_active_set(self):
        root = ET.fromstring(example("slam"))
        config = root.find("Config")
        config.set("activeConfigSet", "2")
        selected = ET.SubElement(config, "ConfigSet", id="2")
        ET.SubElement(selected, "Input", name="questSaved", boolean="true")
        ET.SubElement(selected, "Input", name="enemyLightningResist", number="80")
        ET.SubElement(selected, "Input", name="enemyIsBoss", string="Boss")
        xml = ET.tostring(root)

        def inputs(**kwargs):
            q, _ = model.prepare(xml, **kwargs)
            sets = ET.fromstring(q["xml"]).findall("Config/ConfigSet")
            self.assertEqual(len(sets[0]), 0)
            return {s.get("name"): s.attrib for s in sets[1]}

        self.assertEqual(inputs()["enemyLightningResist"]["number"], "80")
        self.assertNotIn("resistancePenalty", inputs())
        self.assertNotIn("enemyIsBoss", inputs(boss="normal"))
        self.assertNotIn("enemyLightningResist", inputs(boss=""))
        enemy = model.bosses()[0]
        state = inputs(stage=0, distance=5.5, boss=enemy)
        self.assertEqual(state["questSaved"]["boolean"], "true")
        self.assertEqual(state["resistancePenalty"]["number"], "0")
        self.assertEqual(state["enemyLevel"]["number"], str(enemy["level"]))
        self.assertEqual(state["enemyLightningResist"]["number"], str(enemy["lightning"]))
        self.assertEqual(state["enemyDistance"]["number"], "55")

    def test_weapon_set_and_duplicate_skill_indices_survive(self):
        root = ET.fromstring(example("spark"))
        slots = root.find("Items/ItemSet")
        slots.set("weaponSet", "2")
        ET.SubElement(slots, "Slot", name="Weapon 1 Swap", itemId="0")
        group = root.find("Skills/SkillSet")
        group[1].set("set2", "true")
        group.insert(0, ET.Element("Skill", removed="true"))
        group.append(ET.fromstring(ET.tostring(group[2])))
        xml = ET.tostring(root)
        _, meta = model.prepare(xml)
        self.assertEqual(meta["weaponSet"], 2)
        self.assertEqual(meta["skill"], 2)
        self.assertEqual([(g["id"], g["name"]) for g in meta["groups"]], [(2, "Arc"), (3, "Arc")])
        self.assertIn("Weapon 1 Swap", meta["slots"])
        self.assertNotIn("Weapon 1", meta["slots"])
        with self.assertRaises(ValueError):
            model.prepare(xml, skill=1)

    def test_history_is_local_and_isolated_per_build(self):
        self.assertEqual(model.list_builds(), [])
        with self.assertRaisesRegex(ValueError, "No saves"):
            model.dashboard({})
        nested = self.builds / "B"
        nested.mkdir()
        original = example("spark")
        path = self.builds / "main.xml"
        path.write_bytes(original)
        (nested / "main.XML").write_bytes(original)
        (self.root / "outside.xml").write_bytes(original)
        files = {entry["name"]: entry["id"] for entry in model.list_builds()}
        self.assertEqual(set(files), {"B/main", "main"})
        with self.assertRaises(ValueError):
            model.dashboard({"build": "../outside.xml"})
        with patch.object(model, "batch", return_value=[{"stats": {"Life": 100}}]):
            initial = model.dashboard({"build": files["main"]})
            [stamp] = initial["snapshots"]
            self.assertEqual(path.read_bytes(), original)
            path.write_bytes(example("slam"))
            current = model.dashboard({"build": files["main"]})
            self.assertEqual(len(current["snapshots"]), 2)
            old = model.dashboard({"build": files["main"], "snapshot": stamp})
            self.assertEqual(old["build"]["className"], "Sorceress")
            self.assertNotEqual(current["build"]["className"], old["build"]["className"])
            with self.assertRaisesRegex(ValueError, "snapshot"):
                model.dashboard({"build": files["B/main"], "snapshot": stamp})

    def test_rank_non_bow_and_non_damage_skills(self):
        raw = example("spark")
        before = {"stats": {"Life": 100}}
        after = {"stats": {"Life": 160, "EnergyShield": 10, "ReqStr": 20, "Str": 17}}
        data = {"slot": "Ring 2", "rows": [{"id": "x", "raw": "Rarity: NORMAL\nIron Ring"}]}
        with patch.object(model, "batch", side_effect=[[before], [after]]):
            result = model.score(raw, None, None, {}, None, data)
        self.assertIsNone(result["baseline"]["dps"])
        self.assertEqual(result["results"][0]["life"], 160)
        self.assertEqual(result["results"][0]["es"], 10)
        self.assertIn("Str", result["results"][0]["error"])
        self.assertEqual(raw, example("spark"))

    def test_no_items(self):
        _, meta = model.prepare(b'<PathOfBuilding2><Build level="1"/></PathOfBuilding2>')
        self.assertEqual(meta["gear"], {})
        self.assertEqual(meta["profile"], "generic")

    def test_optional_storm_projection_does_not_apply_to_other_weapons(self):
        raw = "Rarity: MAGIC\nIronwood Shortbow\nItem Level: 71\nImplicits: 0"
        projected = model.storm_preview(raw)
        self.assertIn("Quality: 20", projected)
        for source in (projected, raw + "\nCorrupted", raw.replace("Shortbow", "Crossbow"),
                       raw.replace("Shortbow", "Wand")):
            self.assertEqual(model.storm_preview(source), source)

    @unittest.skipUnless(sys.platform == "win32" and (engine.RUNTIME / "lua51.dll").exists(),
                         "Install PoB with setup-pob.ps1 -HeadlessOnly for this integration test")
    def test_local_engine_and_slot_validation(self):
        spark = example("spark")
        ring = "Rarity: MAGIC\nIron Ring\nItem Level: 10\nImplicits: 0\n+40 to maximum Life"
        trials = [model.prepare(spark, secondary=2)[0],
                  model.prepare(spark, changes={"Ring 1": ring})[0],
                  model.prepare(spark, changes={"Helmet": ring})[0],
                  model.prepare(example("slam"))[0],
                  model.prepare(example("bow"))[0],
                  model.prepare(example("minions"), secondary=2)[0]]
        results = model.batch(trials)
        self.assertEqual(results, model.batch(trials))
        baseline, improved, wrong, melee, bow, minions = results
        self.assertGreater(minions["stats"]["Minion.CombinedDPS"], 0)
        self.assertGreater(minions["secondaryStats"]["TotalDot"], 0)
        self.assertGreater(improved["stats"]["Life"], baseline["stats"]["Life"])
        self.assertIn("Helmet", wrong["error"])
        for stats in (baseline["stats"], baseline["secondaryStats"], melee["stats"], bow["rod"], bow["arrow"]):
            self.assertGreater(stats["AverageDamage"], 0)
        self.assertNotEqual(baseline["stats"]["AverageDamage"], baseline["secondaryStats"]["AverageDamage"])


if __name__ == "__main__":
    unittest.main()
