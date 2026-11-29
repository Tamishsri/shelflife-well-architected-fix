# Shot list (optional real footage over the same narration)

Scene timings are in `DEMO_SCRIPT.md`. Record at 1920x1080 and mask the account ID and email.

| Scene | Replace with | Command |
|---|---|---|
| 1 Hook | baseline template, alarm without actions | `git show hackathon-baseline:scripts/package.py` around the `Errors` resource, or `scripts/demo.md` section A ending in `ALARM 0` |
| 6 Proof | test fail then pass | build the baseline template (README, Reproduce), then run `$env:WA_TEMPLATE=...; python -m unittest tests.test_alarm_actions`. Then `Remove-Item Env:WA_TEMPLATE; python -m pytest -q` |
| 6 Proof (live, optional) | alarm action executed | `scripts/demo.md` section B: `Watch-Alarm`, then `Show-Actions` |

After recording, put any email screenshot (address blurred) at `video/assets/email.png` and rebuild with `python scripts/build_all.py`.
