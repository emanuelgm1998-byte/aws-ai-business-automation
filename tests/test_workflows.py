import copy
import tempfile
import unittest
from pathlib import Path

from automation_platform.engine import SalesEngine
from automation_platform.workflows import DEFAULT, WorkflowEngine, validate


class WorkflowAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "sales.db"
        self.sales = SalesEngine(self.path)
        self.workflow = WorkflowEngine(self.sales)
        self.event = {"id": "test-workflow", "name": "Alex", "email": "alex@example.invalid", "consent": True, "intent": "quote"}

    def tearDown(self):
        self.sales.close()
        self.temp.cleanup()

    def test_resume_after_restart(self):
        result = self.workflow.run("run-1", DEFAULT, self.event)
        self.assertEqual(result["status"], "waiting_approval")
        self.assertEqual(len(self.sales.report()["deliveries"]), 0)
        self.sales.close()
        self.sales = SalesEngine(self.path)
        self.workflow = WorkflowEngine(self.sales)
        self.sales.decide(result["proposal_id"], "reviewer")
        result = self.workflow.run("run-1", DEFAULT, self.event)
        self.assertEqual(result["status"], "completed")
        self.workflow.run("run-1", DEFAULT, self.event)
        self.assertEqual(len(self.sales.report()["deliveries"]), 1)

    def test_run_definition_and_input_are_bound(self):
        self.workflow.run("run-1", DEFAULT, self.event)
        changed = dict(DEFAULT, approval_ttl_seconds=5)
        with self.assertRaises(ValueError):
            self.workflow.run("run-1", changed, self.event)
        with self.assertRaises(ValueError):
            self.workflow.run("run-1", DEFAULT, dict(self.event, name="Changed"))

    def test_denial_blocks_run(self):
        result = self.workflow.run("run-1", DEFAULT, self.event)
        self.sales.decide(result["proposal_id"], "reviewer", approve=False)
        result = self.workflow.run("run-1", DEFAULT, self.event)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(self.sales.report()["deliveries"], [])

    def test_changed_payload_blocks_run(self):
        result = self.workflow.run("run-1", DEFAULT, self.event)
        self.sales.decide(result["proposal_id"], "reviewer")
        self.sales.db.execute("UPDATE proposals SET payload='{}'")
        result = self.workflow.run("run-1", DEFAULT, self.event)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(self.sales.report()["deliveries"], [])

    def test_rules_change_qualification(self):
        definition = dict(DEFAULT, qualified_intents=["consultation"])
        self.workflow.run("run-1", definition, self.event)
        self.assertEqual(self.sales.report()["contacts"][0]["status"], "human_review_required")

    def test_actions_and_approval_order_are_restricted(self):
        for steps in [["shell.execute"], ["lead.receive", "messaging.simulate"], list(reversed(DEFAULT["steps"]))]:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                validate(dict(DEFAULT, steps=steps))
        with self.assertRaises(ValueError):
            validate(dict(DEFAULT, approval_ttl_seconds=True))

    def test_invalid_event_rolls_back_run_and_contacts(self):
        with self.assertRaises(ValueError):
            self.workflow.run("run-1", DEFAULT, dict(self.event, consent="yes"))
        self.assertEqual(self.sales.db.execute("SELECT COUNT(*) FROM workflow_runs").fetchone()[0], 0)
        self.assertEqual(self.sales.report()["contacts"], [])

    def test_definition_changes_do_not_mutate_defaults(self):
        changed = copy.deepcopy(DEFAULT)
        changed["qualified_intents"].append("consultation")
        validate(changed)
        self.assertNotIn("consultation", DEFAULT["qualified_intents"])
