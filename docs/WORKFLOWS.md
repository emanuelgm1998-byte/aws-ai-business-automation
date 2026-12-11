# Configurable local sales workflows

Version 0.2.0 adds a restricted JSON workflow contract. The four actions run in the enforced order receive, approval wait, simulated delivery and report summary. JSON input is bounded to 64 KiB. Unknown fields, action names, unsafe order, unsupported versions and invalid qualification settings are rejected. Runtime validation additionally requires lowercase, nonblank qualification intents.

```bash
python -m automation_platform configure --output workflow.local.json
python -m automation_platform validate workflow.local.json
python -m automation_platform run examples/lead.json --workflow workflow.local.json --run-id review-001
```

The response contains `proposal_id`. Approve that proposal with a distinct local reviewer, then repeat the same run command.

```bash
python -m automation_platform approve PROPOSAL_ID --reviewer local-reviewer
python -m automation_platform run examples/lead.json --workflow workflow.local.json --run-id review-001
python -m automation_platform report
```

The run waits durably in SQLite. Resume binds the original workflow hash and input hash. Changing either requires a new run identifier and, for new business content, a new event identifier. Existing event identifiers retain their original proposals and decisions. Qualification changes apply when a new event creates its proposal.

Denial, expiration, changed approved content and missing consent block execution. Each invocation takes a SQLite write transaction. Business operations use savepoints inside the workflow transaction, preserving the original standalone CLI behavior. A crash before commit rolls back the current invocation. Completed local deliveries remain idempotent.

The current contract supports this fixed action sequence with configurable intent rules and approval lifetime. General branching, arbitrary step composition, retry policies, YAML parsing and cloud execution remain future work. Reviewer names remain local test actors. The JSON schema documents the contract and the runtime validator enforces it without third-party dependencies.
