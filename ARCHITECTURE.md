# Architecture

![before/after](submission/architecture.png)

- **Invoke:** an operator calls the Lambda planner synchronously with IAM. There is no public endpoint.
- **Data:** the planner reads one immutable input version from a private, versioned, TLS-only S3 bucket. It writes a content-addressed report with a conditional put, so a retried job writes nothing new.
- **Observe:** logs go to a JSON log group with 14-day retention. The CloudWatch `Errors` alarm watches the function.
- **Notify (the fix):** the alarm's `AlarmActions` is an SNS topic with an email subscription. The address is the `AlertEmail` parameter.
  - The topic policy allows only `cloudwatch.amazonaws.com` to call `sns:Publish` on this topic, with `aws:SourceAccount` = this account and `aws:SourceArn` like this account's alarm ARNs. `tests/test_topic_policy.py` enforces this.
  - The topic is unencrypted by design: CloudWatch alarms can't publish to an `aws/sns`-encrypted topic.
- **IaC:** `scripts/package.py` generates one CloudFormation template from source, and `cfn-lint` is clean.
