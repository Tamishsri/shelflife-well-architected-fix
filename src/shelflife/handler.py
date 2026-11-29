"""Synchronous IAM-authorized Lambda adapter; no public HTTP endpoint."""
import json
import logging
import os
import time

import boto3
from botocore.config import Config
from shelflife.planner import canonical_bytes, plan

MAX_BYTES = 4 * 1024 * 1024
S3 = boto3.client("s3", config=Config(
    connect_timeout=3, read_timeout=10,
    retries={"mode": "standard", "total_max_attempts": 3},
))
LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)


def handler(event, context):
    started = time.perf_counter()
    if not isinstance(event, dict) or set(event) != {"key", "version_id"}:
        raise ValueError("provide key and immutable S3 version_id")
    key, version = event["key"], event["version_id"]
    if not isinstance(key, str) or not key.startswith("inputs/") or not key.endswith(".json") or len(key) > 200:
        raise ValueError("input must be a JSON object under inputs/")
    if not isinstance(version, str) or not version or version == "null" or len(version) > 1024:
        raise ValueError("a non-null S3 version_id is required")
    response = S3.get_object(Bucket=os.environ["DATA_BUCKET"], Key=key, VersionId=version)
    with response["Body"] as body:
        if response["ContentLength"] > MAX_BYTES:
            raise ValueError("input exceeds 4 MiB")
        payload = body.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("input exceeds 4 MiB")
    report = plan(json.loads(payload))
    output_key = f"reports/{report['policy']}/{report['input_sha256']}.json"
    # Conditional create prevents duplicate versions when the same job is retried.
    try:
        S3.put_object(Bucket=os.environ["DATA_BUCKET"], Key=output_key,
                      Body=canonical_bytes(report), ContentType="application/json",
                      ServerSideEncryption="AES256", IfNoneMatch="*")
    except S3.exceptions.ClientError as error:
        if error.response["Error"]["Code"] != "PreconditionFailed":
            raise
    LOGGER.info(json.dumps({"event": "plan_completed", "input_sha256": report["input_sha256"],
                           "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                           "allocated_portions": report["summary"]["allocated_portions"]}))
    return {"report_key": output_key, **report["summary"]}
