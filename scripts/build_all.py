"""Regenerate docs and the narrated video from evidence files. Every number is read from evidence.

MODE is "live" when evidence/live/summary.json exists, else "local". No AWS calls.
Usage: python scripts/build_all.py [--docs-only]
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RAW = Path.home() / "wa-review-artifacts"
REPO = "https://github.com/Tamishsri/shelflife-well-architected-fix"
COMPARE = f"{REPO}/compare/hackathon-baseline...wa-fix"


def sh(*args, **kw):
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, **kw).stdout


def mask(text):
    text = re.sub(r"(?<!\d)\d{12}(?!\d)", "<acct>", text)
    return re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", text)


# ---------- evidence ----------

FULL = {"Not": "Not Implemented", "Partial": "Partially Implemented"}


def parse_report(path):
    text = path.read_text(encoding="utf-8")
    totals = re.search(r"Implemented (\d+), Partially (\d+), Not (\d+), N/A (\d+), Cannot Determine (\d+)", text)
    medium = text.split("Medium:", 1)[1].split("Low:", 1)[0]
    low = text.split("Low:", 1)[1].split("## Cross", 1)[0]
    rows = {m.group(1): {"status": FULL.get(m.group(2).strip(), m.group(2).strip()), "evidence": m.group(3).strip()}
            for m in re.finditer(r"^\| ((?:OPS|SEC|REL|PERF|COST|SUS)\d\d) \| ([^|]+) \| ([^|]+) \|", text, re.M)}
    return {
        "skill": "aws-well-architected-review", "skill_version": int(re.search(r"version (\d+)", text).group(1)),
        "mode": "quick", "scope": "all pillars + Cloud Foundations",
        "capabilities": int(re.search(r"(\d+) capabilities", text).group(1)),
        "bp_total": int(re.search(r"(\d+) BP IDs", text).group(1)),
        "bp_pages_read": re.search(r"BP pages read: (\d+ / \d+)", text).group(1),
        "status_counts": dict(zip(["implemented", "partial", "not", "na", "cannot_determine"], map(int, totals.groups()))),
        "findings": {"critical": 0 if "No Critical or High" in text else None, "high": 0 if "No Critical or High" in text else None,
                     "medium": len(re.findall(r"^- M\d", medium, re.M)), "low": len(re.findall(r"^\| L\d", low, re.M))},
        "medium_findings": [mask(l[2:]) for l in medium.strip().splitlines() if l.startswith("- M")],
        "low_findings": [mask(l) for l in low.strip().splitlines() if l.startswith("| L")],
        "rows": {k: rows[k] for k in ("OPS06", "REL06", "SEC03", "SEC08") if k in rows},
    }


def alarm_excerpt(template):
    res = template["Resources"]
    alarm = res["Errors"]
    out = {"Errors": {"Type": alarm["Type"], "Properties": {k: alarm["Properties"][k] for k in
           ("AlarmActions", "MetricName", "Threshold") if k in alarm["Properties"]}}}
    if "AlertTopic" in res:
        out["AlertTopic"] = {"Type": res["AlertTopic"]["Type"], "Properties": res["AlertTopic"]["Properties"]}
        out["AlertTopicPolicy"] = {"Type": res["AlertTopicPolicy"]["Type"],
                                   "Statement": res["AlertTopicPolicy"]["Properties"]["PolicyDocument"]["Statement"]}
    return out


def refresh_evidence():
    """Rebuild sanitized evidence from raw local artifacts when they exist; otherwise keep committed copies."""
    (EV / "review").mkdir(parents=True, exist_ok=True)
    for phase in ("before", "after"):
        raw = RAW / f"{phase}-quick/aws-well-architected-review-report.md"
        if raw.exists():
            (EV / f"review/{phase}.json").write_text(json.dumps(parse_report(raw), indent=2) + "\n", encoding="utf-8")
    (EV / "templates").mkdir(exist_ok=True)
    if sh("git", "tag", "-l", "hackathon-baseline").strip():
        wt = RAW / "build-baseline-wt"
        if wt.exists():
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=ROOT, capture_output=True)
        sh("git", "worktree", "add", "--detach", str(wt), "hackathon-baseline")
        try:
            subprocess.run([sys.executable, "scripts/package.py"], cwd=wt, check=True, capture_output=True)
            before = json.loads((wt / "build/template.json").read_text(encoding="utf-8"))
            (ROOT / "build").mkdir(exist_ok=True)
            shutil.copy(wt / "build/template.json", ROOT / "build/baseline-template.json")
        finally:
            sh("git", "worktree", "remove", "--force", str(wt))
        (EV / "templates/before-alarm.json").write_text(json.dumps(alarm_excerpt(before), indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "scripts/package.py"], cwd=ROOT, check=True, capture_output=True)
    after = json.loads((ROOT / "build/template.json").read_text(encoding="utf-8"))
    (EV / "templates/after-alarm.json").write_text(json.dumps(alarm_excerpt(after), indent=2) + "\n", encoding="utf-8")


def clean_output(text):
    for variant in {str(ROOT), str(ROOT).replace("\\", "/"), ROOT.as_posix()}:
        text = text.replace(variant, "<repo>")
    return mask(text)


def capture_tests():
    """Run the regression test against the baseline template and the full suite on the fix; save real output."""
    env = {k: v for k, v in os.environ.items() if k != "WA_TEMPLATE"}
    base = ROOT / "build/baseline-template.json"
    if base.exists():
        r = subprocess.run([sys.executable, "-m", "unittest", "-v", "tests.test_alarm_actions"], cwd=ROOT,
                           env={**env, "WA_TEMPLATE": str(base), "PYTHONPATH": str(ROOT / "src")}, capture_output=True, text=True)
        (EV / "before/test-run.txt").write_text(clean_output(r.stderr), encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("test suite failed on the fix:\n" + r.stdout[-2000:])
    (EV / "after/test-run.txt").write_text(clean_output(r.stdout), encoding="utf-8")


def tests_result(path):
    text = path.read_text(encoding="utf-8")
    ran = int(re.search(r"Ran (\d+) tests?", text).group(1))
    failed = re.search(r"failures=(\d+)", text)
    return {"ran": ran, "failed": int(failed.group(1)) if failed else 0, "ok": bool(re.search(r"^OK", text, re.M)),
            "failing_tests": re.findall(r"^FAIL: (\w+)", text, re.M)}


def load():
    j = lambda p: json.loads((EV / p).read_text(encoding="utf-8"))
    e = {"before": j("before/measure.json")["alarm_actions"], "after": j("after/measure.json")["alarm_actions"],
         "rb": j("review/before.json"), "ra": j("review/after.json"),
         "xb": j("templates/before-alarm.json"), "xa": j("templates/after-alarm.json")}
    b_run = (EV / "before/test-run.txt").read_text(encoding="utf-8")
    a_run = (EV / "after/test-run.txt").read_text(encoding="utf-8")
    e["tb"] = {"ran": int(re.search(r"Ran (\d+) tests?", b_run).group(1)),
               "failed": int(re.search(r"failures=(\d+)", b_run).group(1)),
               "failing_tests": re.findall(r"^FAIL: (\w+)", b_run, re.M)}
    e["ta"] = {"ran": int(re.search(r"(\d+) passed", a_run).group(1)), "failed": 0}
    e["run_b"] = [re.sub(r" \(tests\.[^)]*\)", "", l) for l in b_run.splitlines() if re.match(r"(test_\w+ .*\.\.\. |AssertionError|Ran |FAILED|OK)", l)][:8]
    e["run_a"] = [l for l in a_run.splitlines() if l.strip()][-2:]
    live = EV / "live/summary.json"
    e["live"] = j("live/summary.json") if live.exists() else None
    e["mode"] = "live" if e["live"] else "local"
    e["m1_lines"] = re.search(r"package\.py:(\d+-\d+)", e["rb"]["rows"]["OPS06"]["evidence"]).group(1)
    fb, fa = e["rb"]["findings"], e["ra"]["findings"]
    e["tot_b"], e["tot_a"] = sum(fb.values()), sum(fa.values())
    stmt = e["xa"]["AlertTopicPolicy"]["Statement"][0]
    e["policy"] = {"principal": stmt["Principal"]["Service"], "action": stmt["Action"], "conds": stmt["Condition"]}
    return e


def frac(m):
    return f"{m['alarms_with_actions']}/{m['alarms_total']}"


# ---------- docs ----------

def live_rows(e):
    if not e["live"]:
        return ""
    l = e["live"]
    return (f"| Live: alarm actions executed after injected error (5-min window) | {l['baseline_actions_executed']} | "
            f"{l['fixed_actions_executed']} |\n| Live: seconds from error injection to SNS action executed | n/a | "
            f"{l['fixed_action_delay_s']} |\n")


def headline(e):
    s = (f"Alarms with a notification target in the generated template: **{frac(e['before'])} -> {frac(e['after'])}**. "
         f"Regression test: **{e['tb']['failed']} failed** on the baseline, **{e['ta']['ran']}/{e['ta']['ran']} passed** on the fix. "
         f"AFTER review: OPS06 **{e['rb']['rows']['OPS06']['status']} -> {e['ra']['rows']['OPS06']['status']}**.")
    if e["live"]:
        s += f" Live: SNS action executed {e['live']['fixed_action_delay_s']} s after an injected error."
    return s


def write_readme(e):
    fb, fa = e["rb"]["findings"], e["ra"]["findings"]
    pol = e["policy"]
    evidence_kind = ("template-level, review-level and live-run" if e["live"] else
                     "template-level and review-level (local; no live run is claimed). The live reproduction steps are in `scripts/demo.md`")
    text = f"""# ShelfLife: Let the Agent Review You

![ShelfLife cover](submission/cover.png)

**Problem:** the ShelfLife Lambda's error alarm could fire with nobody to tell: it had no alarm actions.
**Finding:** the AWS Agent Toolkit Well-Architected Review skill (v{e['rb']['skill_version']}, Quick mode) flagged it as Medium finding M1 (OPS06 / REL06), `scripts/package.py:{e['m1_lines']}`.
**Fix:** an email-subscribed SNS topic as the alarm action, with a topic policy scoped to this account's CloudWatch alarms.
**Measured result:** {headline(e)}

Evidence is {evidence_kind}. Code diff: [{COMPARE}]({COMPARE})

Demo video: see the hackathon submission.

## Before / after

| Measure | BEFORE (`hackathon-baseline`) | AFTER (`wa-fix`) |
|---|---|---|
| Alarms with AlarmActions (generated template, local) | {frac(e['before'])} | {frac(e['after'])} |
| `tests/test_alarm_actions.py` against that template | {e['tb']['failed']} of {e['tb']['ran']} failed | passed (full suite {e['ta']['ran']}/{e['ta']['ran']}) |
| OPS06 Create an effective event response | {e['rb']['rows']['OPS06']['status']} | {e['ra']['rows']['OPS06']['status']} |
| REL06 Monitor workload resources | {e['rb']['rows']['REL06']['status']} | {e['ra']['rows']['REL06']['status']} |
| Findings Critical / High / Medium / Low | {fb['critical']} / {fb['high']} / {fb['medium']} / {fb['low']} (total {e['tot_b']}) | {fa['critical']} / {fa['high']} / {fa['medium']} / {fa['low']} (total {e['tot_a']}) |
{live_rows(e)}
Total findings went **up** from {e['tot_b']} to {e['tot_a']}: one Medium was resolved, and the fix added one new Low (unencrypted SNS topic) while the residual of M1 (no runbook) is now its own Low. Sources: `evidence/` (`comparison.md`, `before/`, `after/`, `review/`, `templates/`).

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

Topic policy as implemented: Allow `{pol['principal']}` to `{pol['action']}` on the topic only, with `StringEquals aws:SourceAccount` = this account and `ArnLike aws:SourceArn` = `arn:<partition>:cloudwatch:<region>:<account>:alarm:*`. The email address is the `AlertEmail` template parameter, so none is committed.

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
- **Quick mode** judged capabilities from titles plus code; BP pages read {e['ra']['bp_pages_read']}.

## Cost and cleanup

Not running anything costs nothing. A demo deployment (estimate, list prices): about 3 Lambda invocations, 1 alarm prorated from $0.10/month, a few SNS emails (free tier), an empty S3 bucket: under $0.05 if removed the same day. Cleanup commands, including the retained bucket, are in `scripts/demo.md`.

## Limitations

- Evidence is {'live plus local' if e['live'] else 'local: generated templates, tests and review reports'}; planner timings in `evidence/*/measure.json` are exploratory and unrelated to the fix.
- The review is the agent's Quick-mode judgement, not an AWS-certified assessment. Raw review reports are kept private; sanitized extracts are in `evidence/review/`.
- All data is synthetic.

## The app

ShelfLife creates expiry-aware food donation allocation proposals for community kitchens: it matches integer portions by item and delivery zone, prioritizes earlier request dates and urgency, and excludes expired stock. `python scripts/run_local.py examples/demo.json --output build/demo-report.json` runs it locally.
"""
    (ROOT / "README.md").write_text(text, encoding="utf-8")


def write_submission(e):
    fb, fa = e["rb"]["findings"], e["ra"]["findings"]
    pol = e["policy"]
    live = (f" In a live run, the SNS action executed {e['live']['fixed_action_delay_s']} seconds after an injected Lambda error, "
            f"while the baseline executed {e['live']['baseline_actions_executed']} actions in its 5-minute window." if e["live"] else
            " The proof is template-level and review-level; `scripts/demo.md` holds the exact live reproduction steps.")
    text = f"""# Submission: ShelfLife, an alarm that finally tells someone

**The non-obvious part:** the obvious fix for "alarm with no notification" is an SNS topic, and the obvious hardening is to encrypt it with the AWS managed SNS key. That combination silently breaks delivery: CloudWatch alarms cannot publish to a topic encrypted with `aws/sns`. Encryption needs a customer managed KMS key, which adds cost. This fix keeps the topic unencrypted on purpose, says so in the template, and records it as a new Low finding instead of hiding it.

## What it is

ShelfLife is a small serverless planner that creates expiry-aware food donation allocation proposals for community kitchens: an IAM-invoked Lambda reads a versioned input from private S3 and writes a report back. One CloudWatch alarm watches for Lambda errors.

## The review

I ran the AWS Agent Toolkit Well-Architected Review skill (v{e['rb']['skill_version']}) in Quick mode on all pillars plus Cloud Foundations. It read the live framework index ({e['rb']['capabilities']} capabilities, {e['rb']['bp_total']} best practices) and judged each capability from code evidence; Quick mode reads no best-practice pages ({e['rb']['bp_pages_read']}). The AWS MCP server did not connect, so the index was read through a browser. Findings (Critical / High / Medium / Low): {fb['critical']} / {fb['high']} / {fb['medium']} / {fb['low']}.

## What I chose and why

Three findings were worth fixing. A lifecycle rule for old object versions (COST03 / SUS04) acts over days, so its effect cannot be shown in a short video. A CI quality gate (OPS03 / REL08) is not an AWS change. Finding M1 (OPS06 / REL06), an Errors alarm with no AlarmActions at `scripts/package.py:{e['m1_lines']}`, is a real operational gap that a test can prove.

## The change

An SNS topic with an email subscription; the address is the `AlertEmail` template parameter, so no email is committed. A topic policy allows only `{pol['principal']}` to `{pol['action']}`, conditioned on `aws:SourceAccount` equal to this account and `aws:SourceArn` matching this account's alarm ARNs. The alarm's `AlarmActions` points at the topic. A regression test makes the rule permanent: any future alarm added without an SNS target fails the suite.

## Proof

Alarms with a notification target in the generated template went from {frac(e['before'])} to {frac(e['after'])}. A new regression test fails on the baseline template ({e['tb']['failed']} of {e['tb']['ran']}) and the full suite passes on the fix ({e['ta']['ran']} of {e['ta']['ran']}). The AFTER Quick review, same mode and scope, moved OPS06 from {e['rb']['rows']['OPS06']['status']} to {e['ra']['rows']['OPS06']['status']}.{live}

## Trade-offs, plainly

Total findings rose from {e['tot_b']} to {e['tot_a']}: Medium fell from {fb['medium']} to {fa['medium']}, Low rose from {fb['low']} to {fa['low']}. The new ones are the unencrypted topic and the missing runbook, which is why OPS06 is only partially implemented.

## Who benefits

Operators of small serverless workloads, who often have alarms that nobody receives, and anyone hardening SNS who might otherwise break their own alerts with the default key.
"""
    words = len(re.findall(r"\b[\w'/.-]+\b", text))
    if not 350 <= words <= 500:
        raise SystemExit(f"SUBMISSION.md has {words} words; must be 350-500")
    (ROOT / "SUBMISSION.md").write_text(text, encoding="utf-8")
    return words


def write_pack(e):
    one = (f"A Well-Architected review found the error alarm notified nobody; an SNS action with a scoped policy took "
           f"alarms with a notification target from {frac(e['before'])} to {frac(e['after'])}, proven by a regression test.")
    text = f"""# Submission pack (copy-paste)

**Title:** ShelfLife: an alarm that finally tells someone

**One-line summary:** {one}

**Repository URL:** {REPO}

**Video:** (paste the uploaded video URL here when you have it)

**Write-up:** paste the body of `SUBMISSION.md`.

## Checklist
- [ ] Upload `video/shelflife-wa-demo.mp4` and paste its URL above
- [ ] Paste title, summary, write-up and repository URL into the form
- [ ] Check `SUBMIT_READY.md` shows all PASS
- [ ] Submit before Dec 1, 1:29 PM IST
"""
    (ROOT / "SUBMISSION_PACK.md").write_text(text, encoding="utf-8")


# ---------- video ----------

def scenes(e):
    rb, ra, fb, fa = e["rb"], e["ra"], e["rb"]["findings"], e["ra"]["findings"]
    xb = json.dumps(e["xb"]["Errors"]["Properties"], indent=1).splitlines()
    xa_alarm = json.dumps(e["xa"]["Errors"]["Properties"], indent=1).splitlines()
    diff = [l for l in sh("git", "diff", "hackathon-baseline", "wa-fix", "--", "scripts/package.py").splitlines()
            if l.startswith("+") and not l.startswith("+++") and re.search(r"AlertTopic|AlarmActions|Principal|SourceAccount|SourceArn|AlertEmail\"|Unencrypted|managed key", l)]
    diff = [l[1:].strip() for l in diff][:12]
    diff = [mask("+ " + (l if len(l) <= 92 else l[:88] + " ...")) for l in diff]
    G, R, A, W = "green", "red", "amber", "text"
    s = [
        ("An alarm with nobody to tell",
         f"In the ShelfLife baseline, the error alarm can fire, but it has no alarm actions. "
         f"{e['before']['alarms_with_actions']} of {e['before']['alarms_total']} alarms has a notification target. An alarm that can fire, with nobody to tell.",
         [[("baseline (hackathon-baseline) generated template: Resources.Errors", A)],
          [(l, W) for l in xb] + [("AlarmActions: (none)", R)],
          [("alarms with a notification target: " + frac(e["before"]), R)]]),
        ("The app in one line",
         "ShelfLife creates expiry-aware food donation allocation proposals for community kitchens. "
         "An IAM-invoked Lambda reads a versioned input from private S3 and writes a report back. One CloudWatch alarm watches for errors.",
         [[("ShelfLife: expiry-aware food donation allocation proposals", W)],
          [("IAM invoke -> Lambda planner <-> private versioned S3; CloudWatch Errors alarm", W)]],
         "arch_before"),
        ("The review",
         f"I ran the Agent Toolkit Well-Architected Review skill, version {rb['skill_version']}, in Quick mode across all pillars. "
                  f"It found {fb['critical']} critical, {fb['high']} high, {fb['medium']} medium and {fb['low']} low findings. "
         f"Medium finding M1, O-P-S zero six and R-E-L zero six: the errors alarm has no alarm actions, in package dot p y, lines {e['m1_lines'].replace('-', ' to ')}.",
         [[(f"skill: {rb['skill']} v{rb['skill_version']} | mode: Quick | scope: {rb['scope']}", W),
           (f"framework index: {rb['capabilities']} capabilities, {rb['bp_total']} BPs | BP pages read {rb['bp_pages_read']}", W)],
          [(f"findings  critical {fb['critical']}  high {fb['high']}  medium {fb['medium']}  low {fb['low']}", A)],
          [("M1 " + rb["medium_findings"][0][3:][:100], R)]]),
        ("Why this finding",
         "Three findings were candidates. The lifecycle rule for old object versions acts over days, so its effect can't be shown here. "
         "A C I quality gate is not an AWS change. The missing notification is a real operational gap, and a test can prove it.",
         [[("M3 COST03/SUS04 lifecycle rule  -> acts over days, not demonstrable", A)],
          [("M2 OPS03/REL08 CI quality gate  -> not an AWS change", A)],
          [("M1 OPS06/REL06 alarm action     -> real gap, provable by test   CHOSEN", G)]]),
        ("The change",
         "The change adds an SNS topic with an email subscription, whose address is a deploy-time parameter. "
         "A topic policy lets only this account's CloudWatch alarms publish, and the alarm now points at the topic. "
         "The catch: CloudWatch alarms can't publish to a topic encrypted with the AWS managed SNS key, so the topic stays unencrypted instead of paying for a customer managed key.",
         [[("git diff hackathon-baseline wa-fix -- scripts/package.py (added lines)", A)],
          [(l, G) for l in diff],
          [("catch: aws/sns-encrypted topic blocks CloudWatch publish -> left unencrypted (Low L6)", A)]]),
        ("Proof: the regression test",
         f"Here is the regression test running for real. Against the baseline template, {e['tb']['failed']} of {e['tb']['ran']} checks fail: "
         f"the alarm has no target, and no email parameter. Against the fix, the full suite passes, all {e['ta']['ran']} tests.",
         [[("$ WA_TEMPLATE=<baseline template> python -m unittest -v tests.test_alarm_actions", A)]
          + [(l, R if ("FAIL" in l or "Error" in l) else W) for l in e["run_b"]],
          [("", W), ("$ python -m pytest -q", A)] + [(l, G if "passed" in l else W) for l in e["run_a"]]],
         "term"),
        ("Proof: before and after",
         f"Alarms with a notification target go from "
         f"{e['before']['alarms_with_actions']} of {e['before']['alarms_total']} to {e['after']['alarms_with_actions']} of {e['after']['alarms_total']}. "
         f"And the after review moves O-P-S zero six from {rb['rows']['OPS06']['status']} to {ra['rows']['OPS06']['status']}."
         + (f" Live, the S N S action executed {e['live']['fixed_action_delay_s']} seconds after an injected error." if e["live"] else ""),
         [[(f"alarms with a notification target (generated template)", W),
           (f"   hackathon-baseline  {frac(e['before'])}     wa-fix  {frac(e['after'])}", G)],
          [(f"OPS06  {rb['rows']['OPS06']['status']}  ->  {ra['rows']['OPS06']['status']}", G)]
          + ([(f"live: SNS action executed +{e['live']['fixed_action_delay_s']} s after injected error", G)] if e["live"] else [])],
         "arch_full"),
        ("Trade-offs, honestly",
         f"Honestly: total findings went from {e['tot_b']} to {e['tot_a']}. Medium dropped from {fb['medium']} to {fa['medium']}, "
         f"low rose from {fb['low']} to {fa['low']}, including the unencrypted topic and a missing runbook. "
         + ("" if e["live"] else "This evidence is template level and review level; the live steps are in the demo script. ")
         + "Now the alarm has someone to tell.",
         [[(f"findings C/H/M/L  {fb['critical']}/{fb['high']}/{fb['medium']}/{fb['low']} (total {e['tot_b']})  ->  "
            f"{fa['critical']}/{fa['high']}/{fa['medium']}/{fa['low']} (total {e['tot_a']})", A)],
          [("new Low: SNS topic unencrypted (by design) | residual Low: no runbook", A)],
          [("", W), ("END:" + REPO, G)]]),
    ]
    return s


COLORS = {"text": "#e6edf3", "green": "#3fb950", "red": "#f85149", "amber": "#d29922"}


def font(size):
    from PIL import ImageFont
    for f in (r"C:\Windows\Fonts\consola.ttf", "DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def frame(path, title, idx, total, blocks, caption, style=""):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1920, 1080), "#0d1117")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1920, 90], fill="#161b22")
    d.text((60, 22), f"{idx + 1}/{total}  {title}", font=font(44), fill=COLORS["text"])
    d.rectangle([0, 90, int(1920 * (idx + 1) / total), 96], fill=COLORS["green"])
    y, body = 150, font(32 if sum(len(b) for b in blocks) < 16 else 26)
    if style == "term":
        d.rounded_rectangle([50, 125, 1870, 840], radius=14, fill="#161b22", outline="#30363d", width=2)
        for k, c in enumerate(("#f85149", "#d29922", "#3fb950")):
            d.ellipse([70 + k * 30, 138, 86 + k * 30, 154], fill=c)
        y = 175
    for block in blocks:
        for text, color in block:
            if text.startswith("END:"):
                big = font(46)
                w = d.textlength(text[4:], font=big)
                d.text(((1920 - w) / 2, y + 40), text[4:], font=big, fill=COLORS[color])
                y += 120
                continue
            for line in textwrap.wrap(text, 100) or [""]:
                d.text((80, y), line, font=body, fill=COLORS[color])
                y += body.size + 12
        y += 18
    d.rectangle([0, 860, 1920, 1080], fill="#010409")
    cap = font(36)
    for i, line in enumerate(textwrap.wrap(caption, 84)[:2]):
        d.text((80, 900 + i * 52), line, font=cap, fill=COLORS["text"])
    arch = ROOT / "submission/architecture.png"
    if style.startswith("arch") and arch.exists() and len(blocks) >= 2:
        diagram = Image.open(arch).convert("RGB")
        if style == "arch_before":
            diagram = diagram.crop((0, 40, 1600, 300))
        diagram.thumbnail((1760, 860 - y - 20))
        img.paste(diagram, (80, y + 10))
    if LIVE and title.startswith("Proof: before") and len(blocks) >= 3 and EMAIL_PNG.exists():
        shot = Image.open(EMAIL_PNG).convert("RGB")  # user-supplied, address already blurred
        shot.thumbnail((660, 660))
        img.paste(shot, (1200, 170))
    img.save(path)


LIVE = False
EMAIL_PNG = ROOT / "video/assets/email.png"


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duration(path):
    err = subprocess.run([ffmpeg(), "-i", str(path)], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


async def tts(text, out):
    import edge_tts
    for voice in (os.environ.get("WA_VOICE", "en-US-AndrewMultilingualNeural"), "en-US-AndrewNeural", "en-IN-PrabhatNeural"):
        try:
            await edge_tts.Communicate(text, voice, rate=os.environ.get("WA_RATE", "-6%")).save(str(out))
            return voice
        except Exception:
            continue
    raise RuntimeError("edge-tts failed for both voices")


def caption(text):
    """Display form of narration that was spelled out for the TTS voice."""
    for a, b in (("O-P-S zero six", "OPS06"), ("R-E-L zero six", "REL06"), ("A C I", "A CI"), ("S N S", "SNS"), ("package dot p y", "package.py")):
        text = text.replace(a, b)
    return text


def chunks(text, limit=150):
    out, cur, parts = [], "", []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        parts += re.split(r"(?<=[,:])\s+", sentence) if len(sentence) > limit else [sentence]
    for sentence in parts:
        if cur and len(cur) + len(sentence) > limit:
            out.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    return out + ([cur] if cur else [])


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def build_video(e):
    vid = ROOT / "video"
    work = vid / "build"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    sc = scenes(e)
    words = sum(len(s[1].split()) for s in sc)
    if words > 370:
        raise SystemExit(f"narration {words} words > 370")
    clips, srt, script, t0, n = [], [], [], 0.0, 1
    for i, item in enumerate(sc):
        title, narration, beats = item[:3]
        style = item[3] if len(item) > 3 else ""
        own = [vid / "voice" / f"s{i + 1}.{ext}" for ext in ("wav", "mp3", "m4a")]
        own = next((f for f in own if f.exists()), None)
        if own:  # the author's own recording of this scene's DEMO_SCRIPT.md text
            audio, voice = own, "author recording"
        else:
            audio = work / f"s{i}.mp3"
            voice = asyncio.run(tts(narration, audio))
        dur = duration(audio) + 0.6
        segs = chunks(narration)
        weights = [len(s) for s in segs]
        listing, t = [], t0
        for k, seg in enumerate(segs):
            seg_d = dur * weights[k] / sum(weights)
            reveal = min(len(beats), 1 + (k * len(beats)) // len(segs) + (1 if k == len(segs) - 1 else 0))
            png = work / f"s{i}_{k}.png"
            frame(png, title, i, len(sc), beats[:max(1, reveal)], caption(seg), style)
            listing.append(f"file '{png.as_posix()}'\nduration {seg_d:.3f}")
            srt.append(f"{n}\n{srt_time(t)} --> {srt_time(t + seg_d)}\n{caption(seg)}\n")
            n, t = n + 1, t + seg_d
        listing.append(f"file '{(work / f's{i}_{len(segs) - 1}.png').as_posix()}'")
        (work / f"s{i}.txt").write_text("\n".join(listing) + "\n", encoding="utf-8")
        clip = work / f"s{i}.mp4"
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(work / f"s{i}.txt"),
                        "-i", str(audio), "-af", "apad", "-t", f"{dur:.3f}", "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-ar", "48000", "-ac", "2", str(clip)], check=True)
        clips.append(clip)
        script.append(f"## {i + 1}. {title} ({srt_time(t0)[:8]} - {srt_time(t0 + dur)[:8]}, {dur:.1f} s)\n\n{caption(narration)}\n")
        t0 += dur
    (work / "all.txt").write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    out = vid / "shelflife-wa-demo.mp4"
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(work / "all.txt"), "-c", "copy", str(out)], check=True)
    (vid / "shelflife-wa-demo.srt").write_text("\n".join(srt), encoding="utf-8")
    (ROOT / "DEMO_SCRIPT.md").write_text(
        f"# Demo script ({e['mode']} mode, voice {voice}, {words} words, {t0:.1f} s)\n\n"
        "Generated by `scripts/build_all.py` from evidence files; every number is read from `evidence/`.\n\n" + "\n".join(script),
        encoding="utf-8")
    return out, t0, words


def write_benchmarks(e):
    j = lambda p: json.loads((EV / p).read_text(encoding="utf-8"))
    b, a = j("before/measure.json"), j("after/measure.json")
    row = lambda m: (f"| {m['purpose'].split(' ')[0]} | {m['alarm_actions']['alarms_with_actions']}/{m['alarm_actions']['alarms_total']} | "
                     f"{len(m['samples'])} | {m['median_ms']:.1f} | {m['lots']} | {m['seed']} | {m['python']} |")
    live = ""
    if e["live"]:
        live = "\n## Live (AWS)\n\n" + "\n".join(f"- {k}: {v}" for k, v in e["live"].items()) + "\n"
    text = f"""# Benchmarks

Generated by `scripts/build_all.py` from `evidence/before/measure.json` and `evidence/after/measure.json`.

## Method
`scripts/measure.py` (1) regenerates the CloudFormation template from source and counts alarms with at least one `AlarmActions` target (deterministic, the primary metric), and (2) times the pure planner on a seeded synthetic dataset after one excluded warm-up (exploratory only).

| Run | Alarms with action | Trials | Planner median ms | Lots | Seed | Python |
|---|---|---|---|---|---|---|
{row(b)}
{row(a)}

## Limits
- The alarm metric is a static template check, not proof of delivery. Live delivery steps: `scripts/demo.md`.
- Planner timings are local, warm-process and noisy; the fix does not touch the planner, so timing differences between runs are noise, not an effect.
- {'Live results are included below.' if e['live'] else 'No live AWS run is included in this evidence.'}
{live}"""
    (ROOT / "BENCHMARKS.md").write_text(text, encoding="utf-8")


def images(e):
    from PIL import Image, ImageDraw
    out = ROOT / "submission"
    out.mkdir(exist_ok=True)
    img = Image.new("RGB", (1200, 630), "#0d1117")
    d = ImageDraw.Draw(img)
    d.text((60, 60), "ShelfLife", font=font(64), fill=COLORS["text"])
    d.text((60, 150), "An alarm that finally tells someone", font=font(40), fill=COLORS["text"])
    d.text((60, 260), f"alarms with a notification target {frac(e['before'])} -> {frac(e['after'])}", font=font(32), fill=COLORS["green"])
    d.text((60, 320), f"OPS06 {e['rb']['rows']['OPS06']['status']} -> {e['ra']['rows']['OPS06']['status']}", font=font(32), fill=COLORS["green"])
    d.text((60, 380), "Well-Architected Review skill, Quick mode", font=font(28), fill=COLORS["amber"])
    d.text((60, 540), REPO.replace("https://", ""), font=font(26), fill=COLORS["text"])
    img.save(out / "cover.png")
    img = Image.new("RGB", (1600, 700), "#0d1117")
    d = ImageDraw.Draw(img)

    def box(x, y, label, color="text"):
        d.rectangle([x, y, x + 240, y + 70], outline=COLORS[color], width=3)
        d.text((x + 14, y + 20), label, font=font(24), fill=COLORS[color])

    for y0, name, after in ((60, "BEFORE", False), (390, "AFTER", True)):
        d.text((40, y0), name, font=font(34), fill=COLORS["green" if after else "red"])
        y = y0 + 80
        box(40, y, "Operator"); box(360, y, "Lambda planner"); box(680, y, "Errors alarm", "amber")
        d.line([280, y + 35, 360, y + 35], fill=COLORS["text"], width=3)
        d.line([600, y + 35, 680, y + 35], fill=COLORS["text"], width=3)
        if after:
            box(1000, y, "SNS topic", "green"); box(1320, y, "Operator email", "green")
            d.line([920, y + 35, 1000, y + 35], fill=COLORS["green"], width=3)
            d.line([1240, y + 35, 1320, y + 35], fill=COLORS["green"], width=3)
        else:
            d.text((960, y + 20), "no AlarmActions -> nobody told", font=font(26), fill=COLORS["red"])
    img.save(out / "architecture.png")


def main():
    refresh_evidence()
    capture_tests()
    e = load()
    global LIVE
    LIVE = e["mode"] == "live"
    write_readme(e)
    write_benchmarks(e)
    images(e)
    words = write_submission(e)
    write_pack(e)
    print(f"mode={e['mode']} submission_words={words}")
    if "--docs-only" not in sys.argv:
        out, secs, nw = build_video(e)
        print(f"video={out.name} seconds={secs:.1f} narration_words={nw}")


if __name__ == "__main__":
    main()
