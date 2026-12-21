"""Offline bridge tests. Both the planner and the mailbox are test fixtures."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from arena import pob_bridge as bridge


BODY = {"query": {"status": {"option": "securable"}, "stats": []}, "sort": {"price": "asc"}}
SEARCH = "search/poe2/Test%20League"
NOW = 1_800_000_000


class BridgeTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.box = root / "mailbox"
        self.box.mkdir()
        self.pending = self.box / "request.json"
        self.enterContext(patch.object(bridge, "MAILBOX", self.box))
        self.enterContext(patch.object(bridge.time, "time", return_value=NOW))
        self.sleep = self.enterContext(patch.object(bridge.time, "sleep",
                                         side_effect=AssertionError("unexpected wait")))
        self.call = self.enterContext(patch.object(bridge.subprocess, "call",
                                        side_effect=AssertionError("unexpected launch")))
        self.original = b"-- test launcher\n"
        self.entry = root / "Launch.lua"
        self.entry.write_bytes(self.original)
        exe = root / "test.exe"
        exe.touch()
        self.enterContext(patch.object(bridge, "engine", SimpleNamespace(PORTABLE=root, EXE=exe)))
        self.enterContext(patch.object(bridge, "os", SimpleNamespace(environ={"TEST": "1"})))
        self.enterContext(patch.object(bridge, "LAUNCH_HASH", hashlib.sha256(self.original).hexdigest()))

    def heartbeat(self, state="authenticated", age=1):
        flag = self.box / "session"
        flag.write_text(state, encoding="ascii")
        os.utime(flag, (NOW - age, NOW - age))

    def test_authenticated_round_trip(self):
        self.heartbeat()
        for path, body, fields in (
            (SEARCH, BODY, {"op": "search", "league": "Test League", "query": json.dumps(BODY)}),
            ("fetch/a,b?query=test_id", None, {"op": "fetch", "ids": "a,b", "queryId": "test_id"}),
        ):
            response = {"result": ["a", "b"]} if body else {"result": [{"id": "a"}, {"id": "b"}]}

            def reply(_):
                message = json.loads(self.pending.read_text(encoding="utf-8"))
                ident = message.pop("id")
                self.assertRegex(ident, r"^[a-f0-9]{32}$")
                self.assertEqual(message.pop("expires"), NOW + bridge.TIMEOUT)
                self.assertEqual(message, fields)
                (self.box / (ident + ".json")).write_text(json.dumps(response), encoding="utf-8")

            self.sleep.side_effect = reply
            self.assertEqual(bridge.request(path, body), response)
            self.assertEqual([p.name for p in self.box.iterdir()], ["session"])

    def test_malformed_operations_never_reach_mailbox(self):
        self.heartbeat()
        for path, body in (
            ("search/pc/Standard", BODY), ("search/poe2/%2e%2e", BODY),
            ("search/poe2/Bad%2FLeague", BODY), (SEARCH, None), (SEARCH, {"query": {}}),
            (SEARCH, {"query": {"min": float("nan")}, "sort": {}}),
            ("fetch/a?query=b", BODY), ("fetch/a?query=b&other=c", None),
            ("fetch/" + ",".join(map(str, range(11))) + "?query=b", None),
            ("fetch/a?query=../b", None), ("whisper", {}),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                bridge.request(path, body)
        self.assertFalse(self.pending.exists())
        self.sleep.assert_not_called()

    def test_missing_stale_future_and_unsigned_sessions(self):
        self.assertEqual(bridge.pob_status(), "offline")
        for state, age in (("authenticated", 8), ("authenticated", -2), ("invalid", 1),
                           ("sign-in-required", 1)):
            self.heartbeat(state, age)
            self.assertEqual(bridge.pob_status(), "sign-in-required" if state == "sign-in-required" else "offline")
            with self.assertRaises(ValueError):
                bridge.request(SEARCH, BODY)
            self.assertFalse(self.pending.exists())

    def test_pending_request_is_never_overwritten(self):
        self.heartbeat()
        self.pending.write_text("another requester", encoding="utf-8")
        with self.assertRaises(ValueError):
            bridge.request(SEARCH, BODY)
        self.assertEqual(self.pending.read_text(encoding="utf-8"), "another requester")

    def test_timeout_cleans_up(self):
        self.heartbeat()
        with patch.object(bridge, "TIMEOUT", 0), self.assertRaisesRegex(ValueError, "timed out"):
            bridge.request(SEARCH, BODY)
        self.assertFalse(self.pending.exists())

    def test_launcher_rejects_changed_source_or_active_session(self):
        self.entry.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            bridge.launch()
        self.assertEqual(self.entry.read_bytes(), b"changed")
        self.entry.write_bytes(self.original)
        self.heartbeat("sign-in-required")
        with self.assertRaisesRegex(ValueError, "already open"):
            bridge.launch()
        self.assertEqual(self.entry.read_bytes(), self.original)
        self.call.assert_not_called()

    def test_launcher_restores_original_even_after_failure(self):
        def fake_launch(command, *, cwd, env):
            self.assertEqual(command, [str(bridge.engine.EXE)])
            self.assertEqual(cwd, self.entry.parent)
            self.assertEqual(env, {"TEST": "1", "POE2_AUTOSHOP": "1"})
            self.assertEqual(self.entry.read_bytes(), self.original + bridge.HOOK)
            return 7

        self.call.side_effect = fake_launch
        self.assertEqual(bridge.launch(), 7)
        self.assertEqual(self.entry.read_bytes(), self.original)
        self.assertNotIn("POE2_AUTOSHOP", bridge.os.environ)
        self.call.side_effect = OSError("test launch failed")
        with self.assertRaises(OSError):
            bridge.launch()
        self.assertEqual(self.entry.read_bytes(), self.original)
        self.assertFalse(self.entry.with_name("Launch.autoshop.tmp").exists())

    def test_launcher_preserves_edits_made_while_running(self):
        self.call.side_effect = lambda *args, **kwargs: self.entry.write_bytes(b"upstream update")
        bridge.launch()
        self.assertEqual(self.entry.read_bytes(), b"upstream update")
