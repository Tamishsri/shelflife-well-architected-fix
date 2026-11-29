# Live demo: WA finding M1 (Errors alarm with no notification)

Run these by hand in PowerShell from the repo root, and only after you approve the spend.
It's billable but expected to be near $0 (see "Cost" below). The error injection never touches S3.
Keep the account ID and your email out of git, screenshots and logs.

## 0. Setup (once)

```powershell
$env:AWS_REGION = "ap-south-2"; $Stack = "shelflife-wa-demo"; $env:ALERT_EMAIL = Read-Host "Alert email"
```

```powershell
git worktree add --detach "$HOME\wa-review-artifacts\baseline-wt" hackathon-baseline; python "$HOME\wa-review-artifacts\baseline-wt\scripts\package.py"; Copy-Item "$HOME\wa-review-artifacts\baseline-wt\build\template.json" "$HOME\wa-review-artifacts\baseline-template.json"; git worktree remove --force "$HOME\wa-review-artifacts\baseline-wt"
```

```powershell
'{"bad": 1}' | Set-Content -Encoding ascii "$HOME\wa-review-artifacts\bad-event.json"
```

## A. BASELINE: the alarm fires and nobody is notified

```powershell
aws cloudformation deploy --stack-name $Stack --template-file "$HOME\wa-review-artifacts\baseline-template.json" --capabilities CAPABILITY_IAM
```

```powershell
$Fn = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id Planner --query StackResourceDetail.PhysicalResourceId --output text; $Alarm = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id Errors --query StackResourceDetail.PhysicalResourceId --output text
```

Inject one real Lambda error. The handler rejects the event with a ValueError before any S3 call:

```powershell
$T0 = Get-Date; aws lambda invoke --function-name $Fn --cli-binary-format raw-in-base64-out --payload "fileb://$HOME/wa-review-artifacts/bad-event.json" "$HOME\wa-review-artifacts\out.json"; "injected at $($T0.ToUniversalTime().ToString('o'))"
```

Poll the alarm for up to 5 minutes, recording the state and its actions:

```powershell
for ($i=0; $i -lt 20; $i++) { $s = aws cloudwatch describe-alarms --alarm-names $Alarm --query "MetricAlarms[0].[StateValue,length(AlarmActions)]" --output text; "$([int]((Get-Date)-$T0).TotalSeconds)s  state/actions: $s"; if ($s -like "ALARM*") { break }; Start-Sleep 15 }
```

Expected baseline evidence: `ALARM  0`, meaning the alarm fired with 0 actions, and no email arrives.

```powershell
aws cloudwatch describe-alarm-history --alarm-name $Alarm --history-item-type Action --query "length(AlarmHistoryItems)"
```

That returns `0` because no action was ever attempted.

## B. FIXED: same error, email arrives

```powershell
git checkout wa-fix; python scripts/package.py
```

```powershell
aws cloudformation deploy --stack-name $Stack --template-file build/template.json --capabilities CAPABILITY_IAM --parameter-overrides "AlertEmail=$env:ALERT_EMAIL"
```

1. Open the "AWS Notification - Subscription Confirmation" email and click **Confirm subscription**.
2. Wait until the alarm is back to `OK`. It returns to `OK` about 1 to 2 minutes after the last error, because missing data counts as not breaching.

```powershell
aws cloudwatch describe-alarms --alarm-names $Alarm --query "MetricAlarms[0].[StateValue,length(AlarmActions)]" --output text
```

When it shows `OK  1`, inject the same error and note the time:

```powershell
$T1 = Get-Date; aws lambda invoke --function-name $Fn --cli-binary-format raw-in-base64-out --payload "fileb://$HOME/wa-review-artifacts/bad-event.json" "$HOME\wa-review-artifacts\out.json"; "injected at $($T1.ToUniversalTime().ToString('o'))"
```

```powershell
for ($i=0; $i -lt 20; $i++) { $s = aws cloudwatch describe-alarms --alarm-names $Alarm --query "MetricAlarms[0].[StateValue,length(AlarmActions)]" --output text; "$([int]((Get-Date)-$T1).TotalSeconds)s  state/actions: $s"; if ($s -like "ALARM*") { break }; Start-Sleep 15 }
```

```powershell
aws cloudwatch describe-alarm-history --alarm-name $Alarm --history-item-type Action --query "AlarmHistoryItems[0].[Timestamp,HistorySummary]" --output text
```

Record the email's received time minus `$T1`. That is the time to notification, the primary live metric.

## Cleanup (do the same day)

The stack's bucket has `Retain`, so delete it separately. It stays empty because the demo never uploads.

```powershell
$Bucket = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id DataBucket --query StackResourceDetail.PhysicalResourceId --output text
```

```powershell
aws cloudformation delete-stack --stack-name $Stack; aws cloudformation wait stack-delete-complete --stack-name $Stack
```

```powershell
aws s3api list-object-versions --bucket $Bucket --query "length(Versions || ``[]``)"
```

If that prints `0`:

```powershell
aws s3api delete-bucket --bucket $Bucket
```

The log group in the stack is deleted with the stack. The Lambda also creates no other log group because it logs to the stack's group.

## Cost (estimate, not a quote)

These are list prices, before any free tier:
- Lambda: about 3 invocations of under 1 s → under $0.01.
- 1 standard CloudWatch alarm: $0.10 per month, prorated to hours.
- SNS email: under 10 messages, and the first 1,000 per month are free.
- S3: an empty bucket costs nothing.
- Logs: a few KB.

Expected total if cleaned up the same day: under $0.05.
