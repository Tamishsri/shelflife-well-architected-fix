"""The SNS topic policy must stay scoped as implemented: CloudWatch only, this account, alarm ARNs."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TopicPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.check_call([sys.executable, str(ROOT / "scripts/package.py")], cwd=ROOT, stdout=subprocess.DEVNULL)
        cls.res = json.loads((ROOT / "build/template.json").read_text(encoding="utf-8"))["Resources"]

    def statements(self):
        return self.res["AlertTopicPolicy"]["Properties"]["PolicyDocument"]["Statement"]

    def test_no_wildcard_principal(self):
        for st in self.statements():
            self.assertNotEqual(st["Principal"], "*")
            self.assertEqual(st["Principal"], {"Service": "cloudwatch.amazonaws.com"})

    def test_publish_only_to_this_topic(self):
        for st in self.statements():
            self.assertEqual(st["Action"], "sns:Publish")
            self.assertEqual(st["Resource"], {"Ref": "AlertTopic"})

    def test_conditions_as_implemented(self):
        cond = self.statements()[0]["Condition"]
        self.assertEqual(cond["StringEquals"]["aws:SourceAccount"], {"Ref": "AWS::AccountId"})
        self.assertEqual(cond["ArnLike"]["aws:SourceArn"],
                         {"Fn::Sub": "arn:${AWS::Partition}:cloudwatch:${AWS::Region}:${AWS::AccountId}:alarm:*"})

    def test_topic_unencrypted_by_design(self):
        # CloudWatch alarms cannot publish to a topic using the AWS managed key (aws/sns).
        self.assertNotEqual(self.res["AlertTopic"]["Properties"].get("KmsMasterKeyId"), "alias/aws/sns")


if __name__ == "__main__":
    unittest.main()
