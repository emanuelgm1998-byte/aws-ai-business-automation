"""Transactional sales simulation with durable approval and delivery records."""

import hashlib
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class SalesEngine:
    def __init__(self, database):
        Path(database).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(database, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS contacts (
                id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                consent INTEGER NOT NULL, status TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY, input_hash TEXT NOT NULL, contact_id TEXT NOT NULL,
                FOREIGN KEY(contact_id) REFERENCES contacts(id));
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, contact_id TEXT NOT NULL,
                payload TEXT NOT NULL, payload_hash TEXT NOT NULL, expires REAL NOT NULL,
                requester TEXT NOT NULL, reviewer TEXT, status TEXT NOT NULL,
                FOREIGN KEY(event_id) REFERENCES events(id),
                FOREIGN KEY(contact_id) REFERENCES contacts(id));
            CREATE TABLE IF NOT EXISTS deliveries (
                proposal_id TEXT PRIMARY KEY, payload TEXT NOT NULL, delivered REAL NOT NULL,
                FOREIGN KEY(proposal_id) REFERENCES proposals(id));
            CREATE TABLE IF NOT EXISTS followups (
                proposal_id TEXT PRIMARY KEY, due REAL NOT NULL, status TEXT NOT NULL,
                FOREIGN KEY(proposal_id) REFERENCES proposals(id));
            CREATE TABLE IF NOT EXISTS audit (
                sequence INTEGER PRIMARY KEY, action TEXT NOT NULL,
                reference TEXT NOT NULL, at REAL NOT NULL);
        """)

    def close(self):
        self.db.close()

    def _audit(self, action, reference):
        self.db.execute("INSERT INTO audit(action,reference,at) VALUES(?,?,?)", (action, reference, time.time()))

    def receive(self, event, *, requester="local-operator", ttl=3600, qualified_intents=None):
        if not isinstance(event, dict) or set(event) != {"id", "email", "name", "consent", "intent"}:
            raise ValueError("Expected id, email, name, consent and intent")
        for key in ("id", "email", "name", "intent"):
            if not isinstance(event[key], str) or not event[key].strip() or len(event[key]) > 500:
                raise ValueError(f"Invalid {key}")
        if type(event["consent"]) is not bool:
            raise ValueError("Consent must be a boolean")
        if type(ttl) is not int or not 1 <= ttl <= 86400:
            raise ValueError("Approval lifetime must be 1–86400 seconds")
        if not requester or len(requester) > 100:
            raise ValueError("Invalid local requester")
        email = event["email"].strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise ValueError("Invalid email")
        fingerprint = digest(event)
        nested = self.db.in_transaction
        self.db.execute("SAVEPOINT business_operation" if nested else "BEGIN IMMEDIATE")
        try:
            existing = self.db.execute("SELECT * FROM events WHERE id=?", (event["id"],)).fetchone()
            if existing:
                if existing["input_hash"] != fingerprint:
                    raise ValueError("Event identifier already belongs to different content")
                proposal = self.db.execute("SELECT id FROM proposals WHERE event_id=?", (event["id"],)).fetchone()
                self.db.execute("RELEASE business_operation" if nested else "COMMIT")
                return proposal["id"]
            contact = self.db.execute("SELECT id FROM contacts WHERE email=?", (email,)).fetchone()
            contact_id = contact["id"] if contact else str(uuid.uuid4())
            status = "qualified" if event["intent"].lower() in (qualified_intents if qualified_intents is not None else {"quote", "purchase", "demo"}) else "human_review_required"
            if not event["consent"]:
                status = "opted_out"
            self.db.execute("INSERT INTO contacts VALUES(?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET name=excluded.name,consent=excluded.consent,status=excluded.status", (contact_id, email, event["name"], int(event["consent"]), status))
            self.db.execute("INSERT INTO events VALUES(?,?,?)", (event["id"], fingerprint, contact_id))
            payload = {"recipient": email, "body": f"Hello {event['name']}, thank you for your inquiry. Our team will review your {event['intent']} request.", "channel": "local-simulation"}
            proposal_id = str(uuid.uuid4())
            self.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?)", (proposal_id, event["id"], contact_id, json.dumps(payload), digest(payload), time.time() + ttl, requester, None, "pending"))
            self._audit("lead_received", event["id"])
            self._audit("proposal_prepared", proposal_id)
            self.db.execute("RELEASE business_operation" if nested else "COMMIT")
            return proposal_id
        except Exception:
            self.db.execute("ROLLBACK TO business_operation" if nested else "ROLLBACK")
            if nested:
                self.db.execute("RELEASE business_operation")
            raise

    def decide(self, proposal_id, reviewer, *, approve=True):
        if not reviewer or len(reviewer) > 100:
            raise ValueError("A local reviewer name is required")
        nested = self.db.in_transaction
        self.db.execute("SAVEPOINT business_operation" if nested else "BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
            if row is None:
                raise ValueError("Unknown proposal")
            if row["status"] != "pending":
                raise ValueError("Proposal is already decided")
            if row["requester"] == reviewer:
                raise ValueError("Independent local reviewer required")
            if row["expires"] <= time.time():
                raise ValueError("Approval expired")
            if digest(json.loads(row["payload"])) != row["payload_hash"]:
                raise ValueError("Proposal content changed")
            status = "approved" if approve else "denied"
            self.db.execute("UPDATE proposals SET status=?,reviewer=? WHERE id=?", (status, reviewer, proposal_id))
            self._audit(status, proposal_id)
            self.db.execute("RELEASE business_operation" if nested else "COMMIT")
        except Exception:
            self.db.execute("ROLLBACK TO business_operation" if nested else "ROLLBACK")
            if nested:
                self.db.execute("RELEASE business_operation")
            raise

    def deliver(self, proposal_id):
        nested = self.db.in_transaction
        self.db.execute("SAVEPOINT business_operation" if nested else "BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
            if row is None:
                raise ValueError("Unknown proposal")
            if row["status"] == "delivered":
                self.db.execute("RELEASE business_operation" if nested else "COMMIT")
                return False
            if row["status"] != "approved" or row["expires"] <= time.time():
                raise ValueError("Valid approval required")
            if digest(json.loads(row["payload"])) != row["payload_hash"]:
                raise ValueError("Approved content changed")
            contact = self.db.execute("SELECT consent FROM contacts WHERE id=?", (row["contact_id"],)).fetchone()
            if not contact["consent"]:
                raise ValueError("Contact consent required")
            self.db.execute("INSERT INTO deliveries VALUES(?,?,?)", (proposal_id, row["payload"], time.time()))
            self.db.execute("INSERT INTO followups VALUES(?,?,?)", (proposal_id, time.time() + 86400, "proposed"))
            self.db.execute("UPDATE proposals SET status='delivered' WHERE id=?", (proposal_id,))
            self.db.execute("UPDATE contacts SET status='contacted' WHERE id=?", (row["contact_id"],))
            self._audit("simulated_delivery", proposal_id)
            self.db.execute("RELEASE business_operation" if nested else "COMMIT")
            return True
        except Exception:
            self.db.execute("ROLLBACK TO business_operation" if nested else "ROLLBACK")
            if nested:
                self.db.execute("RELEASE business_operation")
            raise

    def overview(self):
        """Return aggregate simulation counts without exposing contact or message data."""
        rows = self.db.execute("""
            SELECT CASE
                WHEN p.status IN ('delivered', 'denied') THEN p.status
                WHEN p.expires <= ? THEN 'expired'
                WHEN c.consent = 0 THEN 'opted_out'
                ELSE p.status END AS bucket, COUNT(*) AS amount
            FROM proposals AS p JOIN contacts AS c ON p.contact_id = c.id
            GROUP BY bucket
        """, (time.time(),))
        counts = dict.fromkeys(("pending", "approved", "expired", "opted_out", "denied", "delivered"), 0)
        counts.update({row["bucket"]: row["amount"] for row in rows})
        return {"mode": "local-simulation", "total_proposals": sum(counts.values()), "counts": counts}

    def report(self):
        return {table: [dict(row) for row in self.db.execute(f"SELECT * FROM {table}")]
                for table in ("contacts", "proposals", "deliveries", "followups", "audit")}
