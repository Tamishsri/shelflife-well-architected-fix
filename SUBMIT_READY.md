# Submit readiness

| Check | Result | Detail |
|---|---|---|
| Video <= 180 s with audio | PASS | 162.2 s, audio stream present |
| SUBMISSION.md 350-500 words | PASS | 454 words |
| No placeholder tokens | PASS | none |
| Leak scan | FAIL | secret: scripts/preflight_submit.py:42:            "secret": r"AKIA[0-9A-Z]{16}|ASIA[0-9 |
| Repo public (HTTP 200) | PASS | HTTP 200 |
| Both tags on remote | PASS | both on remote |
| README headline numbers | PASS | headline numbers on first screen |
| Demo stacks gone | PASS | no stacks possible: CloudFormation not activated for this account (OptInRequired) |
