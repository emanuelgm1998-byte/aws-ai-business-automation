# Validation

Executed locally on Windows with Python 3.10 on 2026-12-10.

`python -m unittest discover -s tests -v` passed 10 tests. Covered replay across restart, concurrent delivery, event-content conflicts, contact deduplication, consent revocation, pending/denied approval, self-approval, expiration at approval and delivery, payload changes and invalid input.

The demo ran twice against the same database. Both runs reported one contact and one simulated delivery.

An initial SQL placeholder-count error was corrected before rerunning the suite successfully.

Terraform, cloud integrations, React, external identity and security scanners are pending implementation or validation. Linux-native installation is untested. Reviewer separation is simulated locally.

## Distribution acceptance

Two equivalent ZIP builds produced matching SHA-256 hashes. After extraction into a new temporary directory, every manifest entry matched, all ten tests passed, and the PowerShell installer succeeded twice. The HTML report was opened in Chrome and captured in assets/sales-report.png.
