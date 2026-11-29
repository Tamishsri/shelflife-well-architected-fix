# Live demo: WA finding M1 (Errors alarm with no notification)

Run these by hand in one PowerShell window from the repo root, and only after you approve the spend.
It's billable but expected to be near $0 (see "Cost" below). The error injection never touches S3.
Every AWS output goes through `Hide-Acct`, which masks any 12-digit account ID.
Keep your email out of the recording.

## 0. Setup and transcript

```powershell
New-Item -ItemType Directory -Force "$HOME\wa-review-artifacts\live" | Out-Null; Start-Transcript -Path "$HOME\wa-review-artifacts\live\demo-$((Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')).txt"
```

```powershell
function Hide-Acct { process { "$_" -replace '\d{12}', '<acct>' } }; function Stamp($m) { "[{0}] {1}" -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'), $m }
```

```powershell
$env:AWS_REGION = "ap-south-2"; $Stack = "shelflife-wa-demo"; $W = "$HOME\wa-review-artifacts"
```

Type the email address off-screen. It's not echoed:

```powershell
$env:ALERT_EMAIL = Read-Host "Alert email"
```

```powershell
git worktree add --detach "$W\baseline-wt" hackathon-baseline; python "$W\baseline-wt\scripts\package.py"; Copy-Item "$W\baseline-wt\build\template.json" "$W\baseline-template.json"; git worktree remove --force "$W\baseline-wt"; '{"bad": 1}' | Set-Content -Encoding ascii "$W\bad-event.json"
```

Helpers that print the alarm's state and action history, without ARNs or account IDs:

```powershell
function Show-State { aws cloudwatch describe-alarm-history --alarm-name $Alarm --history-item-type StateUpdate --max-items 5 --query "AlarmHistoryItems[].[Timestamp,HistorySummary]" --output text | Hide-Acct }
```

```powershell
function Show-Actions { "action history entries: " + (aws cloudwatch describe-alarm-history --alarm-name $Alarm --history-item-type Action --query "length(AlarmHistoryItems)" --output text); aws cloudwatch describe-alarm-history --alarm-name $Alarm --history-item-type Action --max-items 3 --query "AlarmHistoryItems[].[Timestamp,HistorySummary]" --output text | Hide-Acct }
```

Poll every 15 s for up to 5 minutes and print a stamped line only when the state changes:

```powershell
function Watch-Alarm($T) { $last = ""; for ($i=0; $i -lt 20; $i++) { $s = aws cloudwatch describe-alarms --alarm-names $Alarm --query "MetricAlarms[0].[StateValue,length(AlarmActions)]" --output text; if ($s -ne $last) { Stamp "state/actions: $s  (+$([int]((Get-Date)-$T).TotalSeconds)s)"; $last = $s }; if ($s -like "ALARM*") { break }; Start-Sleep 15 } }
```

## A. BASELINE: the alarm fires and nobody is notified

```powershell
aws cloudformation deploy --stack-name $Stack --template-file "$W\baseline-template.json" --capabilities CAPABILITY_IAM | Hide-Acct; Stamp "baseline stack deployed"
```

```powershell
$Fn = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id Planner --query StackResourceDetail.PhysicalResourceId --output text; $Alarm = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id Errors --query StackResourceDetail.PhysicalResourceId --output text; $Bucket = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id DataBucket --query StackResourceDetail.PhysicalResourceId --output text
```

Inject one real Lambda error. The handler raises a ValueError before any S3 call:

```powershell
$T0 = Get-Date; aws lambda invoke --function-name $Fn --cli-binary-format raw-in-base64-out --payload "fileb://$W/bad-event.json" "$W\out.json" --query FunctionError --output text; Stamp "baseline error injected"
```

```powershell
Watch-Alarm $T0
```

```powershell
Stamp "baseline proof"; Show-State; Show-Actions
```

Expected: the state goes to `ALARM  0`, meaning it fired with 0 actions. The action history shows 0 entries and no email arrives.

## B. FIXED: same error, email arrives

```powershell
git checkout wa-fix; python scripts/package.py; aws cloudformation deploy --stack-name $Stack --template-file build/template.json --capabilities CAPABILITY_IAM --parameter-overrides "AlertEmail=$env:ALERT_EMAIL" | Hide-Acct; Stamp "fixed stack deployed"
```

Open "AWS Notification - Subscription Confirmation" and click **Confirm subscription**. Then check that the subscription is confirmed. A pending one shows `PendingConfirmation`:

```powershell
$Topic = aws cloudformation describe-stack-resource --stack-name $Stack --logical-resource-id AlertTopic --query StackResourceDetail.PhysicalResourceId --output text; aws sns list-subscriptions-by-topic --topic-arn $Topic --query "Subscriptions[].SubscriptionArn" --output text | ForEach-Object { if ($_ -like "*Pending*") { "PendingConfirmation" } else { "Confirmed" } }; Stamp "subscription checked"
```

Wait for `OK  1`. It returns to OK about 1 to 2 minutes after the last error. Re-run this until it does:

```powershell
Stamp ("state/actions: " + (aws cloudwatch describe-alarms --alarm-names $Alarm --query "MetricAlarms[0].[StateValue,length(AlarmActions)]" --output text))
```

```powershell
$T1 = Get-Date; aws lambda invoke --function-name $Fn --cli-binary-format raw-in-base64-out --payload "fileb://$W/bad-event.json" "$W\out.json" --query FunctionError --output text; Stamp "fixed error injected"
```

```powershell
Watch-Alarm $T1
```

When the email arrives, type its received time in UTC (for example `2026-11-30T10:04:12Z`):

```powershell
$Mail = Read-Host "Email received at (UTC)"; Stamp "email received (typed): $Mail  -> +$([int]([datetime]::Parse($Mail).ToUniversalTime() - $T1.ToUniversalTime()).TotalSeconds)s after injection"
```

```powershell
Stamp "fixed proof"; Show-State; Show-Actions
```

Expected: `ALARM  1`, plus an action history entry such as "Successfully executed action ...". The ARN is masked.

## Cleanup (safe to run even if a step failed)

```powershell
Stamp "cleanup start"; foreach ($s in @($Stack, "$Stack-fixed", "$Stack-baseline")) { $b = aws cloudformation describe-stack-resource --stack-name $s --logical-resource-id DataBucket --query StackResourceDetail.PhysicalResourceId --output text 2>$null; if ($b) { $Bucket = $b; "bucket of ${s}: $b" }; aws cloudformation delete-stack --stack-name $s 2>$null; aws cloudformation wait stack-delete-complete --stack-name $s 2>$null; Stamp "stack $s deleted (or never existed)" }
```

The retained bucket stays empty because the demo never uploads. Delete it if it is empty:

```powershell
if ($Bucket) { $n = aws s3api list-object-versions --bucket $Bucket --query "length(Versions || ``[]``)" --output text 2>$null; "objects/versions: $n"; if ($n -eq "0") { aws s3api delete-bucket --bucket $Bucket; Stamp "bucket deleted" } else { "NOT empty: inspect before deleting" } }
```

If `$Bucket` was lost (for example in a new window), find it by name. Stack-created buckets start with the stack name:

```powershell
aws s3api list-buckets --query "Buckets[?starts_with(Name,'shelflife-wa-demo')].Name" --output text
```

Check that nothing is left:

```powershell
aws cloudformation describe-stacks --stack-name $Stack 2>&1 | Select-String "does not exist"; Stamp "cleanup done"; Stop-Transcript
```

**Access keys:** if you created an access key for this demo, especially on the root user, delete it now in the console under IAM → Security credentials, and use an IAM user or role next time.

The transcript stays in `~/wa-review-artifacts/live/`, outside OneDrive. Check it for your email address before sharing any of it.

## Cost (estimate, not a quote)

These are list prices, before any free tier:
- Lambda: about 3 invocations of under 1 s → under $0.01.
- 1 standard CloudWatch alarm: $0.10 per month, prorated.
- SNS email: under 10 messages, and the first 1,000 per month are free.
- S3: an empty bucket costs nothing.
- Logs: a few KB.

Expected total if cleaned up the same day: under $0.05.
