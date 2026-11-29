# Cost and cleanup

**Local:** the evidence in this repo (templates, tests, reviews) costs $0.

**Demo deployment (estimate from list prices, not a quote):**
- Lambda: a few sub-second invocations, under $0.01.
- One standard alarm: $0.10/month, prorated.
- SNS email: a few messages, inside the free 1,000/month.
- S3: an empty bucket.
- Logs: a few KB.

Expected total if removed the same day: under $0.05.

**Cleanup** (exact commands in `scripts/demo.md`; safe to re-run after a failed step):
1. Delete the stack and wait for `stack-delete-complete`.
2. The data bucket is `Retain`. Delete it only if `list-object-versions` shows it's empty. The demo never uploads, so it should be.
3. Check with `describe-stacks` (should say "does not exist") and with the bucket name prefix listing.
4. Delete any access key you created for the demo, and prefer an IAM role over root credentials.
