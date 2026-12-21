"""Synthetic saves only. No character API, installed game or PoB runtime required."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import builds
from arena import first_build, model


XML = b"""<PathOfBuilding2>
  <Build className="Witch" ascendClassName="Infernalist" level="75" mainSocketGroup="2">
    <PlayerStat stat="Life" value="12345"/>
  </Build>
  <Import accountName="private account"/><Notes>private notes</Notes>
  <Tree activeSpec="1"><Spec nodes="1,2,3"/></Tree>
  <Items weaponSet="2"><Slot name="Helmet" itemId="1"/><Item id="1">Rarity: Rare
Private gear
Iron Hat</Item></Items>
  <Skills>
    <Skill set2="false"><Gem nameSpec="Inactive"/></Skill>
    <Skill label="private label"><Gem nameSpec="Fireball"/><Gem nameSpec="Support"/></Skill>
    <Skill><Gem nameSpec="Spark"/></Skill>
  </Skills>
</PathOfBuilding2>"""


class FirstBuildTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.local, self.portable = root / "work/builds", root / "vendor/pob/portable/Builds"
        self.local.mkdir(parents=True)
        self.portable.mkdir(parents=True)
        self.enterContext(patch.object(model, "BUILD_DIRS", dict(local=self.local, portable=self.portable)))
        self.enterContext(patch.object(model.engine, "source_version", return_value="test"))
        self.eval = self.enterContext(patch.object(model, "batch", return_value=[{"stats": {
            "Life": 1600, "EnergyShield": 400, "FireResist": 60, "MissingFireResist": 20,
            "CombinedDPS": 12500, "SpiritUnreserved": -5, "Dex": 75, "ReqDex": 90}}]))

    def test_no_player_build_ignores_demos_and_other_folders(self):
        (self.local / "demo.xml").write_bytes(XML)
        (self.local / "spark.xml").write_bytes(XML)
        (self.local / "renamed.xml").write_bytes(builds.load_build("spark")[0])
        (self.portable / "Settings.xml").write_bytes(b"<settings/>")
        sub = self.portable / "other"
        sub.mkdir()
        (sub / "ignored.xml").write_bytes(XML)
        result = first_build.review()
        self.assertFalse(result["ready"])
        self.assertEqual(result["choices"], [])
        self.assertIn("Import/Export Build", result["instructions"])
        self.assertIn("Items and Skills", result["instructions"])
        self.eval.assert_not_called()

    def test_multiple_choices_relative_and_duplicate_copies_count_once(self):
        (self.local / "one.xml").write_bytes(XML)
        (self.portable / "copy.xml").write_bytes(XML)
        (self.portable / "two.xml").write_bytes(XML.replace(b"75", b"76"))
        result = first_build.review()
        self.assertFalse(result["ready"])
        self.assertEqual(result["choices"], ["work/builds/one.xml", "vendor/pob/portable/Builds/two.xml"])
        self.assertFalse(list(self.local.glob("first-*.xml")))
        self.eval.assert_not_called()

    def test_auto_snapshot_active_skill_and_calculated_stats(self):
        original = self.portable / "character.xml"
        original.write_bytes(XML)
        result = first_build.review()
        self.assertTrue(result["ready"] and result["imported"])
        self.assertEqual(result["skill"], 2)
        self.assertEqual(result["weaponSet"], 2)
        self.assertEqual(result["skillName"], "Fireball")
        self.assertEqual(self.eval.call_args.args[0][0]["skill"], 2)
        self.assertEqual(result["stats"]["Life"], 1600)
        self.assertIn("20 points below", " ".join(result["impressions"]))
        self.assertIn("15 below", " ".join(result["warnings"]))
        self.assertNotIn("private", json.dumps(result).lower())
        again = first_build.review()
        self.assertFalse(again["imported"])
        self.assertEqual(again["snapshot"], result["snapshot"])
        saved, = self.local.glob("*.xml")
        self.assertEqual(saved.read_bytes(), XML)
        self.assertEqual(original.read_bytes(), XML)

    def test_named_code_overrides_discovery_and_never_overwrites(self):
        code = builds.encode_build(XML)
        with patch.object(first_build, "_choices", side_effect=AssertionError("unrelated saves")):
            result = first_build.review(code)
            saved = self.local / Path(result["snapshot"]).name
            saved.write_bytes(b"existing data")
            with self.assertRaises(ValueError):
                first_build.review(XML.decode())
            self.assertEqual(saved.read_bytes(), b"existing data")

    def test_unavailable_group_is_disclosed_and_no_skills_requires_import(self):
        result = first_build.review(XML.replace(b'mainSocketGroup="2"', b'mainSocketGroup="1"').decode())
        self.assertEqual(result["skill"], 2)
        self.assertIn("disabled", result["warnings"][0])
        self.eval.reset_mock()
        result = first_build.review("<PathOfBuilding2><Build/></PathOfBuilding2>")
        self.assertFalse(result["ready"])
        self.eval.assert_not_called()
