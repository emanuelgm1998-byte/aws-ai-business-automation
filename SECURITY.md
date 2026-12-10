# Security boundaries

The local preview has no network client or external delivery adapter. Inputs are bounded strings and explicit fields. SQL values use parameters. HTML output escapes user-controlled content. Operations commit under SQLite write transactions. Delivery checks approval, content hash, expiry and current contact consent.

The database contains personal contact inputs in plaintext. Use synthetic data for evaluation. The local operator controls the database and is trusted. Reviewer names are not authenticated identities. This preview is scoped to one local operator. Multi-customer isolation and production authentication remain pending.

Report issues privately through the author's LinkedIn contact linked in the README. Include a minimal synthetic reproduction.
