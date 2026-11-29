# WA finding M1 (OPS06 / REL06): before vs after

Review: aws-well-architected-review skill v5, quick mode, all pillars + Cloud Foundations, live framework index (57 capabilities, 261 BPs; BP pages read 0/261 by quick-mode design). BEFORE agent context: Codex built the baseline; both reviews were run by Claude Code.

| Item | BEFORE (hackathon-baseline) | AFTER (wa-fix) |
|---|---|---|
| OPS06 Create an effective event response | Not Implemented: Errors alarm has no AlarmActions | Partially Implemented: alarm -> SNS email topic; no runbook |
| REL06 Monitor workload resources | Partial: alarm, no notification | Partial: alarm notifies; no Throttles/Duration alarms |
| Alarms with AlarmActions (local, generated template) | 0/1 | 1/1 |
| tests/test_alarm_actions.py | 2 failed | 2 passed (14/14 suite) |
| Findings Critical / High / Medium / Low | 0 / 0 / 4 / 5 | 0 / 0 / 3 / 7 |
| Capability status I / P / N / NA / CD | 14 / 22 / 6 / 3 / 12 | 14 / 23 / 5 / 3 / 12 |

New AFTER findings: L6 SEC08 SNS topic unencrypted at rest (deliberate: CloudWatch cannot publish to an aws/sns-key topic; a CMK is billable), L7 OPS06 residual (no runbook).
Live demo timings: recorded by the user in their transcript (not reproduced here).
Sources: evidence/before/, evidence/after/ (local measurements, labeled local).
