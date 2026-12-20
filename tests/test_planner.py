"""Small synthetic game-planner inputs. Neither PoB nor network access is required."""

import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import planner


class PlannerTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.enterContext(patch.object(planner.engine, "calculation_source", return_value=self.root))
        tree = self.root / "TreeData" / "1_0" / "tree.lua"
        tree.parent.mkdir(parents=True)
        tree.write_text(
            '\t\t[12]={\n\t\t\tname="Power",\n\t\t\tstringId="power1"\n\t\t},\n'
            '\t\t[20]={\n\t\t\tisAttribute=true,\n\t\t\tname="Attribute",\n'
            '\t\t\tstringId="strength8"\n\t\t},\n'
            '\t\t[21]={\n\t\t\tisAttribute=true,\n\t\t\tname="Attribute",\n'
            '\t\t\tstringId="dexterity7"\n\t\t},\n', encoding="utf-8")
        gems = self.root / "Data" / "Gems.lua"
        gems.parent.mkdir()
        gems.write_text(
            '\t["skill"] = {\n\t\tname = "Strike",\n\t\tgameId = "skillId",\n\t},\n'
            '\t["buff"] = {\n\t\tname = "Enhance",\n\t\tgameId = "supportId",\n\t},\n',
            encoding="utf-8")
        self.document = self.root / "local.build"
        self.archive = self.root / "variants.zip"

    def test_cli_with_staged_gear_and_attribute_hints(self):
        payload = {
            "name": "Example", "ascendancy": "Example1", "author": "omit me", "link": "omit me",
            "passives": ["power1", {"id": "power1"}, {"id": "strength8", "weapon_set": 1},
                         {"id": "dexterity7", "weapon_set": 2, "additional_text": "<red>{Strength +5}"},
                         "absent"],
            "skills": [{"id": "skillId", "support_skills": ["supportId", {"id": "unknown"}]}],
            "inventory_slots": [{"inventory_id": "Weapon1", "level_interval": [20, 30],
                                 "additional_text": "Weapon with attack speed", "slot_x": 1}],
        }
        self.document.write_text(json.dumps(payload), encoding="utf-8-sig")
        parser = argparse.ArgumentParser()
        planner.register(parser.add_subparsers())
        args = parser.parse_args(["planner", str(self.document)])
        with redirect_stdout(io.StringIO()) as out:
            args.run(args)
        text = out.getvalue()
        self.assertNotIn("omit me", text)
        self.assertNotIn(self.document.name, text)
        variant, = json.loads(text)["variants"]
        self.assertEqual(variant["name"], "Example")
        self.assertEqual(variant["nodes_by_set"], {"0": [12], "1": [20], "2": [21]})
        self.assertEqual(variant["passives"][0]["name"], "Power")
        self.assertEqual(variant["passives"][3]["attribute_hint"], "Strength")
        self.assertEqual(variant["missing_attributes"], [20])
        self.assertEqual(variant["unresolved_passives"], ["absent"])
        self.assertEqual(variant["skills"][0]["name"], "Strike")
        self.assertEqual(variant["skills"][0]["support_skills"][0]["name"], "Enhance")
        self.assertEqual(variant["unresolved_gems"], ["unknown"])
        self.assertEqual(variant["gear_targets"], payload["inventory_slots"])

    def test_zip_keeps_variants_separate_without_extraction(self):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as f:
            f.writestr("first.build", '{"name":"A","skills":["skillId"]}')
            f.writestr("nested/second.BUILD", '{"name":"B","passives":["power1"]}')
            f.writestr("readme.txt", "unrelated")
        a, b = planner.inspect(self.archive)["variants"]
        self.assertEqual(a["skills"][0]["name"], "Strike")
        self.assertEqual(b["nodes_by_set"]["0"], [12])
        self.assertFalse((self.root / "nested").exists())
        self.assertFalse((self.root / "first.build").exists())

    def test_rejects_traversal_and_oversize(self):
        for name in ("../outside.build", "C:\\outside.build", "nested\\..\\outside.build"):
            with self.subTest(name=name):
                with zipfile.ZipFile(self.archive, "w") as f:
                    f.writestr(name, '{"name":"Unsafe"}')
                with self.assertRaisesRegex(ValueError, "Unsafe"):
                    planner.inspect(self.archive)
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as f:
            f.writestr("large.build", b"0" * (planner.MAX_BUILD + 1))
        with self.assertRaisesRegex(ValueError, "large"):
            planner.inspect(self.archive)

    def test_invalid_documents(self):
        for payload in ("{", "[]", '{"name":"A","passives":[{"id":"power1","weapon_set":3}]}',
                        '{"name":"A","skills":[{"id":"skillId","support_skills":false}]}'):
            with self.subTest(payload=payload):
                self.document.write_text(payload, encoding="utf-8")
                with self.assertRaises(ValueError):
                    planner.inspect(self.document)


if __name__ == "__main__":
    unittest.main()
