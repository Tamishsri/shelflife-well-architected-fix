"""Exploratory local measurements, not an AWS or before/after result."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from shelflife.planner import canonical_bytes, plan


def dataset(size, seed):
    rng = random.Random(seed)
    day = datetime(2026, 11, 29)
    lots, requests = [], []
    for index in range(size):
        lots.append({"id": f"lot-{index:05}", "item": f"item-{rng.randrange(8)}",
                     "zone": f"zone-{rng.randrange(5)}", "portions": rng.randint(10, 200),
                     "expires_on": (day + timedelta(days=rng.randrange(-1, 8))).date().isoformat()})
        requests.append({"id": f"request-{index:05}", "item": f"item-{rng.randrange(8)}",
                         "zone": f"zone-{rng.randrange(5)}", "portions": rng.randint(10, 200),
                         "needed_on": (day + timedelta(days=rng.randrange(4))).date().isoformat(),
                         "priority": rng.randint(1, 3)})
    return {"as_of": day.date().isoformat(), "lots": lots, "requests": requests}


def alarm_actions():
    """Regenerate the template locally and count alarms with at least one AlarmActions target."""
    subprocess.check_call([sys.executable, str(ROOT / "scripts/package.py")], cwd=ROOT, stdout=subprocess.DEVNULL)
    resources = json.loads((ROOT / "build/template.json").read_text(encoding="utf-8"))["Resources"]
    alarms = {k: v for k, v in resources.items() if v["Type"] == "AWS::CloudWatch::Alarm"}
    notified = sorted(k for k, v in alarms.items() if v["Properties"].get("AlarmActions"))
    return {"alarms_total": len(alarms), "alarms_with_actions": len(notified),
            "alarms_without_actions": sorted(set(alarms) - set(notified)),
            "label": "local static check of generated template; not an AWS deployment result"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261129)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.size <= 10000 or not 1 <= args.trials <= 30:
        parser.error("size must be 1..10000 and trials 1..30")
    job = dataset(args.size, args.seed)
    expected = canonical_bytes(plan(job))  # one explicit warm-up, excluded
    samples = []
    for trial in range(args.trials):
        started = time.perf_counter_ns()
        report = plan(job)
        elapsed = time.perf_counter_ns() - started
        if canonical_bytes(report) != expected:
            raise RuntimeError("nondeterministic result")
        samples.append({"trial": trial + 1, "elapsed_ms": elapsed / 1000000})
    tracemalloc.start()
    plan(job)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    actions = alarm_actions()
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    result = {"schema_version": 1, "purpose": "exploratory workload characterization; not a remediation comparison",
              "environment": "local", "timestamp_utc": datetime.now(timezone.utc).isoformat(),
              "git_sha": sha, "git_dirty": dirty, "python": platform.python_version(),
              "platform": platform.platform(), "processor": platform.processor(),
              "source_sha256": hashlib.sha256((ROOT / "src/shelflife/planner.py").read_bytes()).hexdigest(),
              "dataset_sha256": hashlib.sha256(canonical_bytes(job)).hexdigest(),
              "output_sha256": hashlib.sha256(expected).hexdigest(), "seed": args.seed,
              "lots": args.size, "requests": args.size, "warmups": 1,
              "samples": samples, "median_ms": statistics.median(s["elapsed_ms"] for s in samples),
              "python_tracemalloc_peak_bytes_separate_trial": peak,
              "summary": report["summary"], "alarm_actions": actions,
              "limitations": ["Not AWS execution or billed cost", "Times exclude input/output serialization",
                              "Warm process; no cold-start measurement", "Memory is Python allocations, not process RSS",
                              "Synthetic demand, no real users", "No architectural finding selected"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"environment": "local", "trials": args.trials,
                      "median_ms": result["median_ms"], "deterministic": True,
                      "alarms_with_actions": f"{actions['alarms_with_actions']}/{actions['alarms_total']}"}, indent=2))


if __name__ == "__main__":
    main()
