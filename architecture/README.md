# Architecture

The implemented local sales workflow uses a single SQLite transaction for each business transition. Unique event identifiers prevent replay. A repeated identifier with changed content is rejected. Contacts use normalized email uniqueness. Each proposal binds its payload hash, requester, reviewer and expiration. Simulated delivery, follow-up creation and audit history commit atomically.

```mermaid
flowchart LR
    A[Synthetic lead] --> B[Validate and deduplicate]
    B --> C[Local CRM]
    C --> D[Deterministic response]
    D --> E[Pending approval]
    E --> F{Valid independent review}
    F -->|Approved, consent, unchanged, unexpired| G[Simulated delivery]
    F -->|Denied or invalid| H[Blocked]
    G --> I[Follow-up proposal]
    I --> J[HTML and JSON report]
    B -. Transactional persistence .-> K[(SQLite)]
    E -.-> K
    G -.-> K
```

## Target AWS ownership

The full specification is in [the target directive](../docs/TARGET-DIRECTIVE.md). The eight planned Terraform stacks are Bootstrap, Security Foundation, Business Data, Integration Gateway, Workflow Automation, AI Intelligence, Business Command Center and Governance. Terraform implementation remains pending.

Resolve the Cognito/gateway dependency by giving shared authentication a foundation ownership contract. Keep frontend delivery independent of API route creation. Shared KMS ownership belongs to Foundation. Data owns durable workflow and approval storage. Workflow adapters consume gateway events and data outputs. AI is optional. Governance consumes exported metrics and resource identifiers. Each stack must document its inputs and outputs before implementation.

For future cloud execution use Standard Step Functions for approval callbacks. Event and action idempotency must be implemented at adapter boundaries. Local transactions validate only the local simulator. External delivery needs provider idempotency or reconciliation after ambiguous failures.

## Trust boundaries

Local reviewer names are simulated actors. The database and CLI are operated by one trusted local user. A user able to edit the database can bypass application controls. Production authentication, authorization, customer isolation, encryption and external action execution require further implementation.
