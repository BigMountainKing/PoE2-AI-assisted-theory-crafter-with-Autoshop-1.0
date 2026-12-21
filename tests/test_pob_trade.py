"""Exercise the public JSON command without account or network access."""
import base64
from contextlib import redirect_stdout
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import assistant_cli
import theorycraft
from arena import sync, trade


def cli(*args):
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    with patch.object(sys, "argv", ["theorycraft.py", "pob-trade", *map(str, args)]), redirect_stdout(out):
        theorycraft.main()
        out.flush()
        return json.loads(out.buffer.getvalue())


class PoBTradeTests(unittest.TestCase):
    def setUp(self):
        self.league = self.enterContext(patch.object(trade, "resolve_league", return_value="Test League"))
        self.mode = self.enterContext(patch.object(sync, "trade_mode", return_value="pob", create=True))
        self.status = self.enterContext(patch.object(sync, "pob_status", return_value="authenticated", create=True))
        self.search = self.enterContext(patch.object(trade, "search", return_value={"rows": [], "total": 0}))

    def test_status_never_searches_or_reports_claimed_listings(self):
        for session in ("authenticated", "sign-in-required", "offline"):
            self.status.return_value = session
            self.assertEqual(cli("--status"), {"game": "PoE2", "league": "Test League", "mode": "pob",
                                               "session": session, "searched": False})
        self.league.assert_called_with(None)
        self.status.reset_mock()
        for mode in ("adapter", "demo"):
            self.mode.return_value = mode
            data = cli("--status", "--league", "Test League")
            self.assertEqual(data["mode"], mode)
            self.assertNotIn("session", data)
        self.league.assert_called_with("Test League")
        self.status.assert_not_called()
        self.search.assert_not_called()

    def test_search_fields(self):
        data = cli("--slot", "Boots", "--price", 1, "--currency", "divine", "--move", 30,
                   "--level", 80, "--min-level", 55, "--life", 120, "--resist", 30, "--chaos-res", 6,
                   "--str", 101, "--dex", 102, "--int", 103, "--limit", 10)
        self.search.assert_called_once_with(dict(slot="Boots", price=1, currency="divine", move=30,
                level=80, minLevel=55, life=120, resist=30, chaosRes=6, str=101, dex=102, int=103,
                limit=10, preset="cheap", league="Test League"))
        self.assertEqual(data["league"], "Test League")
        self.assertTrue(data["searched"])
        self.assertEqual(data["rows"], [])
        self.status.assert_not_called()

    def test_pob_url_carries_unescaped_league_and_only_inner_filters(self):
        for preset, sort in (("dps", {"price": "asc"}), ("deadeye", {"statgroup.0": "desc"})):
            data = cli("--pob-url", "--slot", "Weapon 1", "--price", 10, "--preset", preset,
                       "--base", "Crude Bow", "--min-dps", 100, "--category", "weapon.bow")
            prefix, token = data["url"].rsplit("/", 1)
            self.assertEqual(prefix, "https://www.pathofexile.com/trade2/search/poe2/Test League")
            query = json.loads(gzip.decompress(base64.urlsafe_b64decode(token + "===")))
            self.assertEqual(query, trade.make_query(dict(slot="Weapon 1", price=10, preset=preset,
                             base="Crude Bow", minDps=100, category="weapon.bow"))["query"])
            self.assertEqual(data["sort"], sort)
            self.assertFalse(data["searched"])
        self.search.assert_not_called()
        self.status.assert_not_called()

    def test_rank_file_is_exclusive_and_in_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "offers" / "boots.json"
            args = ["--slot", "Boots", "--price", 1, "--currency", "divine", "-o", path]
            empty = cli(*args)
            self.assertEqual(empty["saved"], 0)
            self.assertFalse(path.exists())
            row = dict(id="first", available=True, raw="Rarity: RARE\nTest\nIron Greaves",
                       price={"amount": 1, "currency": "divine"}, fee=500)
            self.search.return_value = {"rows": [row, row, dict(row, id="gone", available=False),
                dict(row, id="missing", price=None), dict(row, id="wrong", price=dict(amount=1, currency="chaos")),
                *(dict(row, id="bad", price=dict(amount=n, currency="divine")) for n in (2, 0, -1, True, "1"))]}
            self.assertEqual(cli(*args)["saved"], 1)
            self.assertEqual(assistant_cli.read_candidates(path), [dict(row, league="Test League")])
            self.search.reset_mock()
            with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                cli(*args)
            self.search.assert_not_called()
            self.assertEqual(assistant_cli.read_candidates(path)[0]["id"], "first")

    def test_invalid_parameters_do_not_search(self):
        for extra in (("--limit", 101), ("--price", "nan"), ("--status", "-o", "unused.json"),
                      ("--pob-url", "--preset", "mixed")):
            with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                cli("--slot", "Boots", "--price", 1, *extra)
        self.search.assert_not_called()
