"""Exercise trade market selection without contacting GGG or a listing provider."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from arena import trade


class TradeLeagueTests(unittest.TestCase):
    def setUp(self):
        self.get = self.enterContext(patch.object(trade, "urlopen"))
        self.demo = self.enterContext(patch.object(trade, "demo_provider", return_value=False))
        self.request = self.enterContext(patch.object(trade, "request_trade"))

    def leagues(self, *names):
        rows = [{"realm": "poe2", "id": name} for name in names]
        rows.append({"realm": "pc", "id": "Unrelated"})
        self.get.return_value = BytesIO(json.dumps({"result": rows}).encode())

    def test_auto_search_uses_raw_market_and_encoded_path(self):
        self.leagues("Hardcore", "HC Summer League", "Standard", "Summer League", "SSF Summer League")
        self.request.return_value = {"id": "query", "result": [], "total": 0}
        result = trade.search({"league": "  "})
        self.assertEqual(result["league"], "Summer League")
        self.assertEqual(self.request.call_args.args[0], "search/poe2/Summer%20League")
        self.assertEqual(self.get.call_args.args[0].full_url, trade.LEAGUES_URL)
        self.get.assert_called_once()

    def test_mixed_search_returns_resolved_league(self):
        self.leagues("Spring", "HC Spring")
        self.request.return_value = {"id": "query", "result": [], "total": 0}
        self.assertEqual(trade.search({"preset": "mixed"})["league"], "Spring")
        self.get.assert_called_once()

    def test_explicit_demo_and_invalid_names_do_not_lookup(self):
        self.assertEqual(trade.resolve_league("Standard"), "Standard")
        self.assertEqual(trade.league_path({"league": " HC Spring "}), "HC%20Spring")
        for invalid in ("a/b", "x?y", 5, False):
            with self.assertRaises(ValueError):
                trade.resolve_league(invalid)
        self.demo.return_value = True
        self.assertEqual(trade.resolve_league(), "Demo")
        self.get.assert_not_called()

    def test_unavailable_or_ambiguous_never_guesses(self):
        for names in [(), ("Standard", "Hardcore"), ("First", "Second"), ("First", None)]:
            self.leagues(*names)
            with self.assertRaisesRegex(ValueError, "explicitly"):
                trade.search({})
        self.get.return_value = BytesIO(b"malformed")
        with self.assertRaisesRegex(ValueError, "explicitly"):
            trade.search({})
        self.get.side_effect = TimeoutError()
        with self.assertRaisesRegex(ValueError, "explicitly"):
            trade.search({})
        self.request.assert_not_called()

    def test_refresh_requires_original_league(self):
        payload = {"action": "refresh", "ids": ["offer"], "queryId": "query"}
        with self.assertRaisesRegex(ValueError, "original"):
            trade.search(payload)
        self.request.assert_not_called()
        self.request.return_value = {"result": []}
        result = trade.search(dict(payload, league="Previous League"))
        self.assertEqual(result["league"], "Previous League")
        self.get.assert_not_called()
