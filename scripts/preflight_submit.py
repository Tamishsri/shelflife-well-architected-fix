"""Pre-submission checks. Writes SUBMIT_READY.md with PASS/FAIL per check. Read-only (one AWS list call)."""
import json
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Tamishsri/shelflife-well-architected-fix"


def run(*args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True)


def check_video():
    mp4 = ROOT / "video/shelflife-wa-demo.mp4"
    if not mp4.exists():
        return False, "video/shelflife-wa-demo.mp4 missing (run scripts/build_all.py)"
    import imageio_ffmpeg
    err = run(imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(mp4)).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    secs = int(h) * 3600 + int(m) * 60 + float(s)
    audio = "Audio:" in err
    return secs <= 180 and audio, f"{secs:.1f} s, audio stream {'present' if audio else 'MISSING'}"


def check_words():
    n = len(re.findall(r"\b[\w'/.-]+\b", (ROOT / "SUBMISSION.md").read_text(encoding="utf-8")))
    return 350 <= n <= 500, f"{n} words"


def check_placeholders():
    hits = [f"{f}: {t}" for f in ("README.md", "SUBMISSION.md", "SUBMISSION_PACK.md")
            for t in ("TODO", "____", "TBD") if t in (ROOT / f).read_text(encoding="utf-8")]
    return not hits, ", ".join(hits) or "none"


def check_leaks():
    pats = {"12-digit": r"(^|[^0-9a-f])[0-9]{12}([^0-9a-f]|$)",
            "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            "secret": r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIV" r"ATE KEY|ghp_[A-Za-z0-9]{20,}|github_p" r"at_|xox[bp]-"}
    found = []
    for name, pat in pats.items():
        out = run("git", "grep", "-nIE", pat, "--", ".", ":!uv.lock").stdout.splitlines()
        out = [l for l in out if "noreply@anthropic.com" not in l and "users.noreply.github.com" not in l
              ]
        found += [f"{name}: {l[:80]}" for l in out]
    return not found, "; ".join(found[:3]) or "clean (tracked files; uv.lock hashes excluded)"


def check_public():
    try:
        code = urllib.request.urlopen(urllib.request.Request(REPO, method="HEAD"), timeout=20).status
    except Exception as exc:
        return False, str(exc)[:80]
    return code == 200, f"HTTP {code}"


def check_tags():
    out = run("git", "ls-remote", "--tags", REPO + ".git").stdout
    want = ["hackathon-baseline", "hackathon-remediated"]
    missing = [t for t in want if f"refs/tags/{t}" not in out]
    return not missing, "missing: " + ", ".join(missing) if missing else "both on remote"


def check_readme():
    j = lambda p: json.loads((ROOT / "evidence" / p).read_text(encoding="utf-8"))
    b, a = j("before/measure.json")["alarm_actions"], j("after/measure.json")["alarm_actions"]
    rb, ra = j("review/before.json"), j("review/after.json")
    first = "\n".join((ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:12])
    need = [f"{b['alarms_with_actions']}/{b['alarms_total']} -> {a['alarms_with_actions']}/{a['alarms_total']}",
            rb["rows"]["OPS06"]["status"], ra["rows"]["OPS06"]["status"]]
    missing = [n for n in need if n not in first]
    return not missing, "missing: " + ", ".join(missing) if missing else "headline numbers on first screen"


def check_stacks():
    r = run("aws", "cloudformation", "list-stacks", "--region", "ap-south-2", "--query",
            "StackSummaries[?starts_with(StackName,'shelflife-wa-demo') && StackStatus!='DELETE_COMPLETE'].StackName", "--output", "text")
    if r.returncode != 0:
        if "OptInRequired" in r.stderr:
            return True, "no stacks possible: CloudFormation not activated for this account (OptInRequired)"
        return False, "could not list stacks: " + r.stderr.strip()[:80]
    names = r.stdout.strip()
    return not names, names or "none in ap-south-2"


def main():
    checks = [("Video <= 180 s with audio", check_video), ("SUBMISSION.md 350-500 words", check_words),
              ("No placeholder tokens", check_placeholders), ("Leak scan", check_leaks),
              ("Repo public (HTTP 200)", check_public), ("Both tags on remote", check_tags),
              ("README headline numbers", check_readme), ("Demo stacks gone", check_stacks)]
    rows = []
    for name, fn in checks:
        try:
            ok, note = fn()
        except Exception as exc:
            ok, note = False, f"error: {exc}"[:100]
        rows.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {note} |")
    text = "# Submit readiness\n\n| Check | Result | Detail |\n|---|---|---|\n" + "\n".join(rows) + "\n"
    (ROOT / "SUBMIT_READY.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
