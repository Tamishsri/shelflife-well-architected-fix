# Submission: ShelfLife, an alarm that finally tells someone

**The non-obvious part:** the obvious fix for "alarm with no notification" is an SNS topic, and the obvious hardening is to encrypt it with the AWS managed SNS key. That combination silently breaks delivery: CloudWatch alarms cannot publish to a topic encrypted with `aws/sns`. Encryption needs a customer managed KMS key, which adds cost. This fix keeps the topic unencrypted on purpose, says so in the template, and records it as a new Low finding instead of hiding it.

## What it is

ShelfLife is a small serverless planner that creates expiry-aware food donation allocation proposals for community kitchens: an IAM-invoked Lambda reads a versioned input from private S3 and writes a report back. One CloudWatch alarm watches for Lambda errors.

## The review

I ran the AWS Agent Toolkit Well-Architected Review skill (v5) in Quick mode on all pillars plus Cloud Foundations. It read the live framework index (57 capabilities, 261 best practices) and judged each capability from code evidence; Quick mode reads no best-practice pages (0 / 261). The AWS MCP server did not connect, so the index was read through a browser. Findings (Critical / High / Medium / Low): 0 / 0 / 4 / 5.

## What I chose and why

Three findings were worth fixing. A lifecycle rule for old object versions (COST03 / SUS04) acts over days, so its effect cannot be shown in a short video. A CI quality gate (OPS03 / REL08) is not an AWS change. Finding M1 (OPS06 / REL06), an Errors alarm with no AlarmActions at `scripts/package.py:63-68`, is a real operational gap that a test can prove.

## The change

An SNS topic with an email subscription; the address is the `AlertEmail` template parameter, so no email is committed. A topic policy allows only `cloudwatch.amazonaws.com` to `sns:Publish`, conditioned on `aws:SourceAccount` equal to this account and `aws:SourceArn` matching this account's alarm ARNs. The alarm's `AlarmActions` points at the topic. A regression test makes the rule permanent: any future alarm added without an SNS target fails the suite.

## Proof

Alarms with a notification target in the generated template went from 0/1 to 1/1. A new regression test fails on the baseline template (2 of 2) and the full suite passes on the fix (18 of 18). The AFTER Quick review, same mode and scope, moved OPS06 from Not Implemented to Partially Implemented. The proof is template-level and review-level; `scripts/demo.md` holds the exact live reproduction steps.

## Trade-offs, plainly

Total findings rose from 9 to 10: Medium fell from 4 to 3, Low rose from 5 to 7. The new ones are the unencrypted topic and the missing runbook, which is why OPS06 is only partially implemented.

## Who benefits

Operators of small serverless workloads, who often have alarms that nobody receives, and anyone hardening SNS who might otherwise break their own alerts with the default key.
