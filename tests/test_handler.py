import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import boto3
from botocore.stub import Stubber

# Explicit dummy values prevent any credential discovery or network access in tests.
with patch("boto3.client", return_value=boto3.client("s3", region_name="ap-south-1",
        aws_access_key_id="test", aws_secret_access_key="test")):
    from shelflife import handler as adapter
from shelflife.planner import canonical_bytes, plan


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.job = json.loads((Path(__file__).resolve().parents[1] / "examples/demo.json").read_text())
        self.data = canonical_bytes(self.job)
        self.report = plan(self.job)
        self.key = f"reports/{self.report['policy']}/{self.report['input_sha256']}.json"
        self.env = patch.dict(os.environ, {"DATA_BUCKET": "test-shelflife"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def get(self, stub, body=None, size=None):
        stub.add_response("get_object", {"Body": body or io.BytesIO(self.data),
            "ContentLength": len(self.data) if size is None else size},
            {"Bucket": "test-shelflife", "Key": "inputs/demo.json", "VersionId": "version-1"})

    def put_params(self):
        return {"Bucket": "test-shelflife", "Key": self.key, "Body": canonical_bytes(self.report),
                "ContentType": "application/json", "ServerSideEncryption": "AES256", "IfNoneMatch": "*"}

    def test_success(self):
        with Stubber(adapter.S3) as stub:
            self.get(stub)
            stub.add_response("put_object", {}, self.put_params())
            self.assertEqual(adapter.handler({"key": "inputs/demo.json", "version_id": "version-1"}, None)["allocated_portions"], 220)
            stub.assert_no_pending_responses()

    def test_duplicate_report_is_safe(self):
        with Stubber(adapter.S3) as stub:
            self.get(stub)
            stub.add_client_error("put_object", service_error_code="PreconditionFailed", http_status_code=412,
                                  expected_params=self.put_params())
            self.assertEqual(adapter.handler({"key": "inputs/demo.json", "version_id": "version-1"}, None)["report_key"], self.key)
            stub.assert_no_pending_responses()

    def test_storage_failure_is_not_success(self):
        with Stubber(adapter.S3) as stub:
            self.get(stub)
            stub.add_client_error("put_object", service_error_code="AccessDenied", http_status_code=403,
                                  expected_params=self.put_params())
            with self.assertRaises(adapter.S3.exceptions.ClientError):
                adapter.handler({"key": "inputs/demo.json", "version_id": "version-1"}, None)

    def test_oversize_closes_body(self):
        body = io.BytesIO(b"too large")
        with Stubber(adapter.S3) as stub:
            self.get(stub, body=body, size=adapter.MAX_BYTES + 1)
            with self.assertRaises(ValueError):
                adapter.handler({"key": "inputs/demo.json", "version_id": "version-1"}, None)
        self.assertTrue(body.closed)

    def test_unversioned_or_wrong_prefix_rejected(self):
        with Stubber(adapter.S3):
            for event in ({"key": "reports/x.json", "version_id": "v1"},
                          {"key": "inputs/x.json", "version_id": "null"}, {}):
                with self.assertRaises(ValueError):
                    adapter.handler(event, None)
