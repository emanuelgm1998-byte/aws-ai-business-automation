# Architecture decisions

1. Prioritize a durable local Sales Kit acceptance flow before expanding the platform.
2. Use Python's standard library to make the initial preview independently executable without dependency downloads.
3. Use SQLite unique constraints and transactions to make replay and concurrent simulated delivery safe.
4. Bind each approval to immutable payload content and check expiry again at delivery.
5. Keep the full target specification separate from verified implementation status.
6. Maintain white architecture backgrounds and the navy/gold portfolio identity.
