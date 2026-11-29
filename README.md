# ShelfLife

ShelfLife creates expiry-aware food donation allocation proposals for community kitchens. It matches integer portions by item and delivery zone, prioritizes earlier request dates and urgency, and uses stock with the earliest usable expiry first. Every report identifies its exact input by SHA-256.

**Status: original baseline under development; not deployed. No official review finding or before/after improvement is claimed.** All example data is synthetic and authored for this project. No external dataset or model is used.

## Run locally

Python 3.13+ and uv:

```powershell
uv sync --locked
uv run scripts/verify.py
uv run scripts/run_local.py examples/demo.json --output build/demo-report.json
uv run scripts/package.py
uv run cfn-lint build/template.json
```

The demo has 240 requested portions, 220 allocated portions, 20 unmet portions, and 20 expired portions excluded. These are fixture quantities, not improvement metrics or real-world food saved.

## Architecture

```mermaid
flowchart LR
  Operator[Authenticated operator] -->|upload immutable input version| S3[Private versioned S3]
  Operator -->|synchronous IAM invocation| L[Lambda allocation engine]
  S3 -->|read named input version| L
  L -->|conditional content-addressed report| S3
  L --> Logs[CloudWatch logs and error alarm]
```

`scripts/package.py` builds the CloudFormation template from the actual source. It creates no cloud resources. The proposed deployment uses Python 3.13 on ARM64, 512 MiB memory, a 60-second timeout, a narrowly scoped execution role, and no public endpoint. Initial resource settings are unbenchmarked engineering defaults, not optimized results. AWS supplies boto3 in the managed runtime; local dependencies are locked, but its cloud SDK version must be recorded for experiments.

Inputs contain at most 10,000 lots and 10,000 requests, with a 4 MiB cloud input limit. The operator passes an S3 object key and immutable version ID. Retries target the same report key and use conditional creation. Cloud permissions are limited to versioned input reads, report writes, and the workload log group.

## Policy and limitations

- Expiration dates are inclusive. Dates and input quantities are explicit; wall-clock time does not change an allocation.
- Priority is 1 (highest), 2, or 3, within each request date. Ties use request IDs.
- Items and zones must match exactly. All quantities are portions of that item, not weights or nutritional equivalences.
- This is a planning proposal, not stock reservation. Independent jobs do not coordinate inventory. A human must confirm stock and execute distribution.
- No routing, cold-chain checks, allergy advice, food-safety certification, demand prediction, or optimal fairness claim.
- Standard-criticality internal demo; synthetic data only. Production use requires stakeholder validation and appropriate operational controls.
- The error alarm has no notification destination yet; it is visible in CloudWatch. Cloud deployment and audit controls are pending approval.

## Cost and cleanup

No deployment has been performed. Lambda invocations/duration, S3 storage/requests, CloudWatch logs/alarms, and any separately approved audit controls can incur charges. Credits are not a spending cap. A deployment estimate and explicit approval are required before cloud creation or load tests.

The data bucket is retained on stack deletion and replacement. Cleanup requires separately approved deletion of the stack, then all versions and delete markers in the retained synthetic-data bucket, and the bucket itself. Do not execute cleanup against unrelated resources. Locally generated files are under ignored `build/`; confidential review evidence belongs in ignored `review-artifacts/`.

## Provenance

This baseline is newly authored for the hackathon with AI assistance. It is not an existing production application and has no claimed users. Code history records baseline development; the formal baseline tag will follow finding selection. A genuine official Quick review will determine opportunities; no remediation has been selected.

References: [Lambda runtime support](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html), [CloudFormation Lambda resource](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-function.html), [official Agent Toolkit](https://github.com/aws/agent-toolkit-for-aws).
