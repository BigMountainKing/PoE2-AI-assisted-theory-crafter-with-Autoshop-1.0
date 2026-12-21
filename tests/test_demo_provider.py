"""Exercise the documented offline provider through the normal subprocess interface."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import builds
import engine
from arena import model, trade


class DemoProviderTest(unittest.TestCase):
    def setUp(self):
        provider = Path(__file__).resolve().parents[1] / "examples" / "demo_provider.py"
        self.enterContext(patch.dict(os.environ, POE2_TRADE_ADAPTER=str(provider)))
        self.enterContext(patch.object(trade.time, "sleep"))
        self.params = dict(league="Demo", slot="Ring 1", preset="cheap", price=2,
                           level=35, limit=2, currency="exalted")

    def test_search_and_refresh(self):
        result = trade.search(self.params)
        self.assertEqual(result["queryId"], "demo-rings")
        self.assertIsNone(result["link"])
        self.assertTrue(all(r["link"] is None for r in result["rows"]))
        self.assertEqual([(r["id"], r["price"]["amount"], r["fee"]) for r in result["rows"]],
                         [("demo-10", 1, 300), ("demo-40", 2, 800)])
        self.assertIn("+40 to maximum Life", result["rows"][1]["raw"])
        refreshed = trade.search(dict(self.params, action="refresh", queryId=result["queryId"],
                                      ids=["demo-40", "demo-gone"]))
        self.assertEqual(refreshed["missing"], ["demo-gone"])
        self.assertEqual([r["id"] for r in refreshed["rows"]], ["demo-40"])
        self.assertIsNone(refreshed["rows"][0]["link"])

    def test_filters_and_demo_scope(self):
        cheap = trade.search(dict(self.params, price=1))
        self.assertEqual([r["id"] for r in cheap["rows"]], ["demo-10"])
        for other in (dict(league="Standard"), dict(slot="Helmet"), dict(level=9),
                      dict(preset="life"), dict(currency="chaos")):
            with self.subTest(**other):
                self.assertEqual(trade.search({**self.params, **other})["rows"], [])

    @unittest.skipUnless(sys.platform == "win32" and (engine.RUNTIME / "lua51.dll").is_file(),
                         "Windows PoB required")
    def test_practice_purchase(self):
        rows = trade.search(self.params)["rows"]
        raw, _ = builds.load_build("spark")
        scores = model.score(raw, None, None, {}, None, dict(slot="Ring 1", skill=1, rows=rows))
        self.assertEqual(scores["baseline"]["life"], 515)
        self.assertEqual({r["id"]: r["life"] for r in scores["results"] if not r.get("error")},
                         {"demo-10": 504, "demo-40": 536})
