import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from automation_platform.engine import SalesEngine


class SalesAcceptance(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "sales.db"
        self.engine = SalesEngine(self.path)
        self.event = {"id": "event-1", "email": "alex@example.invalid", "name": "Alex", "consent": True, "intent": "quote"}

    def tearDown(self):
        self.engine.close()
        self.directory.cleanup()

    def proposal(self):
        return self.engine.receive(self.event)

    def test_replay_after_restart_preserves_single_delivery(self):
        proposal = self.proposal()
        self.engine.decide(proposal, "reviewer")
        self.assertTrue(self.engine.deliver(proposal))
        self.engine.close()
        self.engine = SalesEngine(self.path)
        self.assertEqual(self.engine.receive(self.event), proposal)
        self.assertFalse(self.engine.deliver(proposal))
        report = self.engine.report()
        self.assertEqual([len(report[k]) for k in ("contacts", "deliveries", "followups")], [1, 1, 1])

    def test_pending_and_denied_block_delivery(self):
        proposal = self.proposal()
        with self.assertRaises(ValueError):
            self.engine.deliver(proposal)
        self.engine.decide(proposal, "reviewer", approve=False)
        with self.assertRaises(ValueError):
            self.engine.deliver(proposal)

    def test_expiration_is_checked_at_delivery(self):
        proposal = self.proposal()
        self.engine.decide(proposal, "reviewer")
        self.engine.db.execute("UPDATE proposals SET expires=0")
        with self.assertRaises(ValueError):
            self.engine.deliver(proposal)

    def test_expiration_is_checked_at_approval(self):
        proposal = self.proposal()
        self.engine.db.execute("UPDATE proposals SET expires=0")
        with self.assertRaises(ValueError):
            self.engine.decide(proposal, "reviewer")

    def test_payload_change_invalidates_delivery(self):
        proposal = self.proposal()
        self.engine.decide(proposal, "reviewer")
        self.engine.db.execute("UPDATE proposals SET payload=?", (json.dumps({"body": "changed"}),))
        with self.assertRaises(ValueError):
            self.engine.deliver(proposal)

    def test_requester_cannot_self_approve(self):
        proposal = self.proposal()
        with self.assertRaises(ValueError):
            self.engine.decide(proposal, "local-operator")

    def test_event_conflict_rolls_back(self):
        self.proposal()
        changed = dict(self.event, name="Someone else")
        with self.assertRaises(ValueError):
            self.engine.receive(changed)
        self.assertEqual(self.engine.report()["contacts"][0]["name"], "Alex")

    def test_revoked_consent_blocks_existing_approval(self):
        proposal = self.proposal()
        self.engine.decide(proposal, "reviewer")
        self.engine.receive(dict(self.event, id="event-2", consent=False))
        with self.assertRaises(ValueError):
            self.engine.deliver(proposal)
        self.assertEqual(len(self.engine.report()["contacts"]), 1)

    def test_invalid_input_is_rejected(self):
        for field, value in [("email", "invalid"), ("consent", "yes"), ("name", ""), ("intent", "x" * 501)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.engine.receive(dict(self.event, **{field: value}))
        self.assertEqual(self.engine.report()["contacts"], [])

    def test_concurrent_delivery_is_single(self):
        proposal = self.proposal()
        self.engine.decide(proposal, "reviewer")
        def deliver(_):
            engine = SalesEngine(self.path)
            try:
                return engine.deliver(proposal)
            finally:
                engine.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(deliver, range(4)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.engine.report()["deliveries"]), 1)


if __name__ == "__main__":
    unittest.main()
