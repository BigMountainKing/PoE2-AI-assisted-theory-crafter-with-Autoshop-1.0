"""The first-run agent must distinguish local calculations, sign-in and verified offers."""
import unittest
from unittest.mock import patch

from arena import onboard


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        def replace(module, name, value=None):
            return self.enterContext(patch.object(module, name, return_value=value))
        replace(onboard.engine, "require_runtime")
        replace(onboard.engine, "EXE").is_file.return_value = True
        self.calc = replace(onboard.engine, "calculate", {"Life": 515})
        self.launch = replace(onboard, "open_planner")
        self.status = replace(onboard.sync, "pob_status", "authenticated")
        self.mode = replace(onboard.sync, "trade_mode", "pob")
        self.review = replace(onboard.first_build, "review", {"ready": True, "impressions": ["Test"]})
        self.resolve = replace(onboard.trade, "resolve_league", "Spring")
        self.search = replace(onboard.trade, "search", {"rows": [{}], "checked": "time"})

    def test_setup_needs_real_build_and_sign_in(self):
        self.status.side_effect = ["offline", "sign-in-required"]
        self.review.return_value = {"ready": False, "instructions": "Import the character."}
        report = onboard.run()
        self.assertEqual(report["status"], "action-needed")
        self.assertIn("Import the character.", report["next"])
        self.assertFalse(report["liveSearchVerified"])
        self.launch.assert_called_once()
        self.search.assert_not_called()

    def test_verify_respects_source_and_probes_one_offer(self):
        report = onboard.run("player.xml", "Spring", verify=True)
        self.launch.assert_not_called()
        self.review.assert_called_once_with("player.xml")
        self.assertEqual(report["build"]["impressions"], ["Test"])
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["sampleRows"], 1)
        self.assertTrue(report["liveSearchVerified"])
        self.resolve.assert_called_once_with("Spring")
        self.assertEqual(self.search.call_args.args[0]["limit"], 1)

    def test_demo_offline_and_denied_access_preserve_player_review(self):
        for mode, session in [("demo", "authenticated"), ("adapter", "authenticated"), ("pob", "offline")]:
            self.mode.return_value = mode
            self.status.return_value = session
            self.assertFalse(onboard.run(verify=True)["liveSearchVerified"])
        self.search.assert_not_called()
        self.status.return_value = "authenticated"
        self.search.side_effect = ValueError("sign-in expired")
        report = onboard.run(verify=True)
        self.assertTrue(report["build"]["ready"])
        self.assertFalse(report["liveSearchVerified"])
        self.assertIn("sign-in expired", report["next"][0])

    def test_local_check_without_network_or_private_saves(self):
        self.assertEqual(onboard.run(check_only=True)["status"], "local-check-passed")
        for fn in [self.launch, self.resolve, self.search, self.review]:
            fn.assert_not_called()
        self.calc.return_value = {"Life": 0}
        with self.assertRaisesRegex(ValueError, "self-test"):
            onboard.run(check_only=True)
