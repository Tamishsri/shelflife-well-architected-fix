"""Regression test for WA finding M1 (OPS06/REL06): every alarm must notify someone.

Checks the generated CloudFormation template locally; no AWS calls. Set WA_TEMPLATE to test
another generated template (for example one built from the hackathon-baseline tag).
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load_template():
    override = os.environ.get("WA_TEMPLATE")
    if override:
        return json.loads(Path(override).read_text(encoding="utf-8"))
    subprocess.check_call([sys.executable, str(ROOT / "scripts/package.py")], cwd=ROOT, stdout=subprocess.DEVNULL)
    return json.loads((ROOT / "build/template.json").read_text(encoding="utf-8"))


class AlarmActionsTest(unittest.TestCase):
    def test_every_alarm_has_an_action_target(self):
        resources = load_template()["Resources"]
        alarms = {k: v for k, v in resources.items() if v["Type"] == "AWS::CloudWatch::Alarm"}
        self.assertTrue(alarms, "template defines no alarms")
        for name, alarm in alarms.items():
            actions = alarm["Properties"].get("AlarmActions")
            self.assertTrue(actions, f"alarm {name} has no AlarmActions target")
            for action in actions:
                target = action.get("Ref") if isinstance(action, dict) else None
                self.assertIn(target, resources, f"alarm {name} action is not a resource in this template")
                self.assertEqual(resources[target]["Type"], "AWS::SNS::Topic")

    def test_notification_email_is_a_parameter(self):
        template = load_template()
        self.assertIn("AlertEmail", template.get("Parameters", {}))
        self.assertNotIn("@", json.dumps(template["Resources"]), "email literal committed in resources")


if __name__ == "__main__":
    unittest.main()
