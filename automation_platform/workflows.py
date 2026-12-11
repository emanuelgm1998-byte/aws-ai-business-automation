"""Versioned local workflow definitions and transactional checkpoints."""
import json
import time
from pathlib import Path

from .engine import digest


DEFAULT = {
    "version": "1.0", "id": "lead-to-crm",
    "approval_ttl_seconds": 3600,
    "qualified_intents": ["quote", "purchase", "demo"],
    "steps": ["lead.receive", "approval.wait", "messaging.simulate", "report.summary"],
}


def validate(definition):
    if not isinstance(definition, dict) or set(definition) != set(DEFAULT):
        raise ValueError("Workflow fields must match the version 1.0 contract")
    if definition["version"] != "1.0":
        raise ValueError("Unsupported workflow version")
    identifier = definition["id"]
    if not isinstance(identifier, str) or not identifier or len(identifier) > 100:
        raise ValueError("Workflow id must contain 1–100 characters")
    ttl = definition["approval_ttl_seconds"]
    if type(ttl) is not int or not 1 <= ttl <= 86400:
        raise ValueError("Approval lifetime must be 1–86400 seconds")
    intents = definition["qualified_intents"]
    if not isinstance(intents, list) or not 1 <= len(intents) <= 50:
        raise ValueError("Provide 1–50 qualification intents")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 100 or item != item.lower() for item in intents):
        raise ValueError("Qualification intents must be nonempty lowercase strings")
    if len(set(intents)) != len(intents):
        raise ValueError("Qualification intents must be unique")
    if definition["steps"] != DEFAULT["steps"]:
        raise ValueError("Version 1.0 requires receive, approval, simulated delivery and summary in order")
    return definition


def load(path):
    with Path(path).open("rb") as stream:
        content = stream.read(65537)
    if len(content) > 65536:
        raise ValueError("Workflow exceeds 64 KiB")
    return validate(json.loads(content))


class WorkflowEngine:
    def __init__(self, sales):
        self.sales = sales
        self.db = sales.db
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS workflow_runs (
                id TEXT PRIMARY KEY, definition_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL, cursor INTEGER NOT NULL,
                status TEXT NOT NULL, proposal_id TEXT, error TEXT,
                created REAL NOT NULL, updated REAL NOT NULL);
        """)

    def run(self, run_id, definition, event):
        validate(definition)
        if not isinstance(run_id, str) or not run_id.strip() or len(run_id) > 100:
            raise ValueError("Run id must contain 1–100 characters")
        definition_hash, event_hash = digest(definition), digest(event)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT * FROM workflow_runs WHERE id=?", (run_id,)).fetchone()
            if row:
                if row["definition_hash"] != definition_hash or row["event_hash"] != event_hash:
                    raise ValueError("Run id is bound to its original workflow and input")
            else:
                self.db.execute("INSERT INTO workflow_runs VALUES(?,?,?,0,'running',NULL,NULL,?,?)",
                                (run_id, definition_hash, event_hash, time.time(), time.time()))
            row = self.db.execute("SELECT * FROM workflow_runs WHERE id=?", (run_id,)).fetchone()
            if row["status"] in {"completed", "blocked"}:
                self.db.execute("COMMIT")
                return dict(row)
            cursor, proposal_id = row["cursor"], row["proposal_id"]
            status, error = "running", None
            for action in definition["steps"][cursor:]:
                if action == "lead.receive":
                    proposal_id = self.sales.receive(event, ttl=definition["approval_ttl_seconds"],
                                                     qualified_intents=definition["qualified_intents"])
                elif action == "approval.wait":
                    proposal = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
                    if proposal["status"] == "denied" or proposal["expires"] <= time.time():
                        status, error = "blocked", "Approval denied or expired"
                        break
                    if proposal["status"] == "pending":
                        status = "waiting_approval"
                        break
                elif action == "messaging.simulate":
                    try:
                        self.sales.deliver(proposal_id)
                    except ValueError as failure:
                        status, error = "blocked", str(failure)
                        break
                cursor += 1
            if cursor == len(definition["steps"]):
                status = "completed"
            self.db.execute("UPDATE workflow_runs SET cursor=?,status=?,proposal_id=?,error=?,updated=? WHERE id=?",
                            (cursor, status, proposal_id, error, time.time(), run_id))
            result = dict(self.db.execute("SELECT * FROM workflow_runs WHERE id=?", (run_id,)).fetchone())
            result["summary"] = {"simulated_deliveries": self.db.execute(
                "SELECT COUNT(*) FROM deliveries WHERE proposal_id=?", (proposal_id,)).fetchone()[0]}
            self.db.execute("COMMIT")
            return result
        except Exception:
            self.db.execute("ROLLBACK")
            raise
