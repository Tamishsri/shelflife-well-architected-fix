# ShelfLife: Let the Agent Review You

![ShelfLife cover](submission/cover.png)

**Problem:** the ShelfLife Lambda's error alarm could fire with nobody to tell: it had no alarm actions.
**Finding:** the AWS Agent Toolkit Well-Architected Review skill (v5, Quick mode) flagged it as Medium finding M1 (OPS06 / REL06), `scripts/package.py:63-68`.
**Fix:** an email-subscribed SNS topic as the alarm action, with a topic policy scoped to this account's CloudWatch alarms.
**Measured result:** Alarms with a notification target in the generated template: **0/1 -> 1/1**. Regression test: **2 failed** on the baseline, **18/18 passed** on the fix. AFTER review: OPS06 **Not Implemented -> Partially Implemented**.

Evidence is template-level and review-level (local; no live run is claimed). The live reproduction steps are in `scripts/demo.md`. Code diff: [https://github.com/Tamishsri/shelflife-well-architected-fix/compare/hackathon-baseline...wa-fix](https://github.com/Tamishsri/shelflife-well-architected-fix/compare/hackathon-baseline...wa-fix)

Demo video: see the hackathon submission.

## Before / after

| Measure | BEFORE (`hackathon-baseline`) | AFTER (`wa-fix`) |
|---|---|---|
| Alarms with AlarmActions (generated template, local) | 0/1 | 1/1 |
| `tests/test_alarm_actions.py` against that template | 2 of 2 failed | passed (full suite 18/18) |
| OPS06 Create an effective event response | Not Implemented | Partially Implemented |
| REL06 Monitor workload resources | Partially Implemented | Partially Implemented |
| Findings Critical / High / Medium / Low | 0 / 0 / 4 / 5 (total 9) | 0 / 0 / 3 / 7 (total 10) |

Total findings went **up** from 9 to 10: one Medium was resolved, and the fix added one new Low (unencrypted SNS topic) while the residual of M1 (no runbook) is now its own Low. Sources: `evidence/` (`comparison.md`, `before/`, `after/`, `review/`, `templates/`).

## Architecture

Before:

```mermaid
flowchart LR
  Op[Operator] -->|IAM invoke| L[Lambda planner]
  L <-->|versioned inputs / reports| S3[Private S3]
  L --> CW[CloudWatch Errors alarm]
  CW -.->|no action| X((nobody))
```

After:

```mermaid
flowchart LR
  Op[Operator] -->|IAM invoke| L[Lambda planner]
  L <-->|versioned inputs / reports| S3[Private S3]
  L --> CW[CloudWatch Errors alarm]
  CW -->|AlarmActions| T[SNS topic]
  T -->|email subscription| Ops[Operator inbox]
```

Topic policy as implemented: Allow `cloudwatch.amazonaws.com` to `sns:Publish` on the topic only, with `StringEquals aws:SourceAccount` = this account and `ArnLike aws:SourceArn` = `arn:<partition>:cloudwatch:<region>:<account>:alarm:*`. The email address is the `AlertEmail` template parameter, so none is committed.

## Reproduce

```powershell
python -m pip install boto3 pytest cfn-lint
python -m pytest -q
python scripts/verify.py
python scripts/measure.py --output build/measure.json
python scripts/package.py
python scripts/build_all.py --docs-only
```

`scripts/measure.py` regenerates the template and counts alarms with an `AlarmActions` target (plus local planner timings). To see the test fail on the baseline, build the template from the `hackathon-baseline` tag in a worktree and run `$env:WA_TEMPLATE = "<that template>"; python -m unittest tests.test_alarm_actions`. Live AWS reproduction (deploy baseline, inject an error, update to the fix, repeat, clean up): `scripts/demo.md`.

## Trade-offs

- **SNS topic not encrypted at rest.** CloudWatch alarms cannot publish to a topic encrypted with the AWS managed key (`aws/sns`); encryption would need a billable customer managed key. Alarm messages carry no workload data. Recorded as new Low finding L6 (SEC08).
- **No runbook or escalation.** OPS06 is Partially, not fully, Implemented (Low L7).
- **Quick mode** judged capabilities from titles plus code; BP pages read 0 / 261.

## Cost and cleanup

Not running anything costs nothing. A demo deployment (estimate, list prices): about 3 Lambda invocations, 1 alarm prorated from $0.10/month, a few SNS emails (free tier), an empty S3 bucket: under $0.05 if removed the same day. Cleanup commands, including the retained bucket, are in `scripts/demo.md`.

## Limitations

- Evidence is local: generated templates, tests and review reports; planner timings in `evidence/*/measure.json` are exploratory and unrelated to the fix.
- The review is the agent's Quick-mode judgement, not an AWS-certified assessment. Raw review reports are kept private; sanitized extracts are in `evidence/review/`.
- All data is synthetic.

## The app

ShelfLife creates expiry-aware food donation allocation proposals for community kitchens: it matches integer portions by item and delivery zone, prioritizes earlier request dates and urgency, and excludes expired stock. `python scripts/run_local.py examples/demo.json --output build/demo-report.json` runs it locally.
