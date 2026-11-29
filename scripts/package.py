"""Generate a self-contained CloudFormation template; does not call AWS."""
import json
from pathlib import Path


def context(why, *must):
    return {"com.aws.cloudformation.Context": {"why": why, "must": list(must)}}


def main():
    root = Path(__file__).resolve().parents[1]
    code = (root / "src/shelflife/planner.py").read_text(encoding="utf-8")
    handler = (root / "src/shelflife/handler.py").read_text(encoding="utf-8")
    handler = handler.replace("from shelflife.planner import canonical_bytes, plan\n", "")
    code += "\n" + handler
    sub = lambda value: {"Fn::Sub": value}
    ref = lambda value: {"Ref": value}
    arn = lambda value: {"Fn::GetAtt": [value, "Arn"]}
    resources = {
        "DataBucket": {
            "Type": "AWS::S3::Bucket", "DeletionPolicy": "Retain", "UpdateReplacePolicy": "Retain",
            "Metadata": context("Versioned job inputs and immutable content-addressed proposals", "private", "TLS only", "no personal data"),
            "Properties": {
                "BucketEncryption": {"ServerSideEncryptionConfiguration": [{"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]},
                "VersioningConfiguration": {"Status": "Enabled"},
                "OwnershipControls": {"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]},
                "PublicAccessBlockConfiguration": {k: True for k in ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"]},
                "Tags": [{"Key": "project", "Value": "shelflife"}],
            }},
        "DataPolicy": {
            "Type": "AWS::S3::BucketPolicy",
            "Metadata": context("Enforce transport encryption", "deny non-TLS"),
            "Properties": {"Bucket": ref("DataBucket"), "PolicyDocument": {
                "Version": "2012-10-17", "Statement": [{"Effect": "Deny", "Principal": "*", "Action": "s3:*",
                    "Resource": [arn("DataBucket"), sub("${DataBucket.Arn}/*")],
                    "Condition": {"Bool": {"aws:SecureTransport": "false"}}}]}}},
        "Logs": {
            "Type": "AWS::Logs::LogGroup",
            "Metadata": context("Bounded retention for operational statistics; no input payload logs", "no personal data"),
            "Properties": {"RetentionInDays": 14}},
        "ExecutionRole": {
            "Type": "AWS::IAM::Role",
            "Metadata": context("Lambda runtime access to this workload only", "read inputs only", "write reports only", "no IAM administration"),
            "Properties": {
                "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
                    "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}]},
                "Policies": [{"PolicyName": "WorkloadAccess", "PolicyDocument": {"Version": "2012-10-17", "Statement": [
                    {"Effect": "Allow", "Action": ["s3:GetObjectVersion"], "Resource": sub("${DataBucket.Arn}/inputs/*")},
                    {"Effect": "Allow", "Action": ["s3:PutObject"], "Resource": sub("${DataBucket.Arn}/reports/*")},
                    {"Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"], "Resource": arn("Logs")}
                ]}}]}},
        "Planner": {
            "Type": "AWS::Lambda::Function",
            "Metadata": context("On-demand allocation for an operator; no idle servers or public API", "synchronous IAM invocation", "immutable input version"),
            "Properties": {
                "Runtime": "python3.13", "Architectures": ["arm64"], "Handler": "index.handler",
                "Role": arn("ExecutionRole"), "MemorySize": 512, "Timeout": 60,
                "Code": {"ZipFile": code},
                "Environment": {"Variables": {"DATA_BUCKET": ref("DataBucket")}},
                "LoggingConfig": {"LogGroup": ref("Logs"), "LogFormat": "JSON"},
                "Tags": [{"Key": "project", "Value": "shelflife"}],
            }},
        "AlertTopic": {
            "Type": "AWS::SNS::Topic",
            # Unencrypted by design: CloudWatch alarms cannot publish to a topic encrypted with the
            # AWS managed key (aws/sns); encryption would need a billable customer managed key.
            "Metadata": context("Operator notification for planner failures", "email from parameter, never committed"),
            "Properties": {"Subscription": [{"Protocol": "email", "Endpoint": ref("AlertEmail")}],
                           "Tags": [{"Key": "project", "Value": "shelflife"}]}},
        "AlertTopicPolicy": {
            "Type": "AWS::SNS::TopicPolicy",
            "Metadata": context("Only this account's CloudWatch alarms may publish", "least privilege"),
            "Properties": {"Topics": [ref("AlertTopic")], "PolicyDocument": {"Version": "2012-10-17", "Statement": [{
                "Effect": "Allow", "Principal": {"Service": "cloudwatch.amazonaws.com"}, "Action": "sns:Publish",
                "Resource": ref("AlertTopic"),
                "Condition": {"StringEquals": {"aws:SourceAccount": ref("AWS::AccountId")},
                              "ArnLike": {"aws:SourceArn": sub("arn:${AWS::Partition}:cloudwatch:${AWS::Region}:${AWS::AccountId}:alarm:*")}}}]}}},
        "Errors": {
            "Type": "AWS::CloudWatch::Alarm",
            "Metadata": context("Failure signal that notifies the operator by email", "monitor the deployed function"),
            "Properties": {"AlarmActions": [ref("AlertTopic")],"Namespace": "AWS/Lambda", "MetricName": "Errors", "Statistic": "Sum", "Period": 60,
                "EvaluationPeriods": 1, "Threshold": 1, "ComparisonOperator": "GreaterThanOrEqualToThreshold",
                "TreatMissingData": "notBreaching", "Dimensions": [{"Name": "FunctionName", "Value": ref("Planner")}]}},
    }
    template = {"AWSTemplateFormatVersion": "2010-09-09",
        "Description": "ShelfLife non-production food donation allocation proposals using synchronous Lambda and private versioned S3.",
        "Metadata": {"AWSToolsMetrics": {"AWSAgentToolkit": "aws-cloudformation@3"}},
        "Parameters": {"AlertEmail": {"Type": "String", "Description": "Operator email for alarm notifications (supplied at deploy time)",
                                      "AllowedPattern": r"[^@\s]+@[^@\s]+", "ConstraintDescription": "an email address"}},
        "Resources": resources,
        "Outputs": {"FunctionName": {"Description": "IAM-only synchronous planner", "Value": ref("Planner")},
                    "BucketName": {"Description": "Private inputs and reports", "Value": ref("DataBucket")}}}
    build = root / "build"
    build.mkdir(exist_ok=True)
    target = build / "template.json"
    target.write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {target.name}: {target.stat().st_size} bytes; no AWS resources changed")


if __name__ == "__main__":
    main()
