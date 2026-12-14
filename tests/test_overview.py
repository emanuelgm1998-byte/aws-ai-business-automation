import json
import unittest
from unittest.mock import patch

from automation_platform.engine import SalesEngine


class OverviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = SalesEngine(":memory:")
        self.addCleanup(self.engine.close)
        self.event = {"id": "alpha", "name": "Alex", "email": "alex@example.invalid", "consent": True, "intent": "quote"}

    def test_aggregate_only_and_no_writes(self):
        reference = self.engine.receive(self.event)
        before = self.engine.report()
        summary = self.engine.overview()
        self.assertEqual(summary["counts"]["pending"], 1)
        self.assertEqual(summary["total_proposals"], 1)
        for private in (reference, self.event["name"], self.event["email"], "alpha", "quote"):
            self.assertNotIn(private, json.dumps(summary))
        self.assertEqual(before, self.engine.report())

    def test_withdrawal_and_expiration(self):
        with patch("automation_platform.engine.time.time", return_value=100):
            proposal = self.engine.receive(self.event, ttl=60)
            self.engine.decide(proposal, "reviewer")
            self.assertEqual(self.engine.overview()["counts"]["approved"], 1)
            self.engine.receive(dict(self.event, id="beta", consent=False), ttl=120)
            self.assertEqual(self.engine.overview()["counts"]["opted_out"], 2)
        with patch("automation_platform.engine.time.time", return_value=160):
            counts = self.engine.overview()["counts"]
            self.assertEqual((counts["expired"], counts["opted_out"]), (1, 1))

    def test_final_decisions_survive_expiry(self):
        with patch("automation_platform.engine.time.time", return_value=100):
            first = self.engine.receive(self.event)
            self.engine.decide(first, "reviewer")
            self.engine.deliver(first)
            second = self.engine.receive(dict(self.event, id="beta"))
            self.engine.decide(second, "reviewer", approve=False)
        summary = self.engine.overview()
        self.assertEqual(summary["counts"]["delivered"], 1)
        self.assertEqual(summary["counts"]["denied"], 1)
        self.assertEqual(summary["total_proposals"], 2)
