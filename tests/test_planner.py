import copy
import json
from pathlib import Path
import random
import unittest

from shelflife.planner import plan


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.job = json.loads((Path(__file__).resolve().parents[1] / "examples/demo.json").read_text())

    def test_expected_allocation(self):
        result = plan(self.job)
        self.assertEqual(result["summary"], {"allocated_portions": 220, "requested_portions": 240,
                                           "unmet_portions": 20, "expired_portions": 20})
        self.assertEqual(result["allocations"][0], {"lot_id": "rice-soon", "request_id": "kitchen-a", "portions": 80})

    def test_order_independence_and_no_input_mutation(self):
        original = copy.deepcopy(self.job)
        expected = plan(self.job)
        self.assertEqual(self.job, original)
        self.job["lots"].reverse()
        self.job["requests"].reverse()
        self.assertEqual(plan(self.job), expected)

    def test_expiry_boundary(self):
        self.job["lots"] = self.job["lots"][:1]
        self.job["requests"] = self.job["requests"][1:2]
        self.assertEqual(plan(self.job)["summary"]["allocated_portions"], 0)

    def test_cross_zone_not_allocated(self):
        for row in self.job["requests"]:
            row["zone"] = "south"
        self.assertEqual(plan(self.job)["summary"]["allocated_portions"], 0)

    def test_invalid_data_rejected(self):
        for bad in (0, -1, True, 1.5, "10", 1000001):
            with self.subTest(bad=bad):
                job = copy.deepcopy(self.job)
                job["lots"][0]["portions"] = bad
                with self.assertRaises(ValueError):
                    plan(job)
        self.job["lots"].append(self.job["lots"][0].copy())
        with self.assertRaises(ValueError):
            plan(self.job)

    def test_priority_tie_break(self):
        self.job["lots"] = self.job["lots"][:1]
        self.job["requests"] = [dict(self.job["requests"][0], id="z", priority=1, portions=80),
                                dict(self.job["requests"][0], id="a", priority=2, portions=80)]
        self.assertEqual(plan(self.job)["allocations"][0]["request_id"], "z")

    def test_randomized_conservation_and_eligibility(self):
        rng = random.Random(20261129)
        for _ in range(100):
            job = {"as_of": "2026-11-29", "lots": [], "requests": []}
            for i in range(25):
                job["lots"].append({"id": f"l{i}", "item": rng.choice(["rice", "lentils"]),
                    "zone": rng.choice(["north", "south"]), "portions": rng.randint(1, 100),
                    "expires_on": rng.choice(["2026-11-28", "2026-11-30", "2026-12-04"])})
                job["requests"].append({"id": f"r{i}", "item": rng.choice(["rice", "lentils"]),
                    "zone": rng.choice(["north", "south"]), "portions": rng.randint(1, 100),
                    "needed_on": rng.choice(["2026-11-29", "2026-12-01"]), "priority": rng.randint(1, 3)})
            result = plan(job)
            lots = {l["id"]: l for l in job["lots"]}
            requests = {r["id"]: r for r in job["requests"]}
            used_lots = dict.fromkeys(lots, 0)
            served = dict.fromkeys(requests, 0)
            for allocation in result["allocations"]:
                lot, request = lots[allocation["lot_id"]], requests[allocation["request_id"]]
                self.assertEqual((lot["item"], lot["zone"]), (request["item"], request["zone"]))
                self.assertGreaterEqual(lot["expires_on"], request["needed_on"])
                self.assertGreater(allocation["portions"], 0)
                used_lots[lot["id"]] += allocation["portions"]
                served[request["id"]] += allocation["portions"]
            remaining = {r["lot_id"]: r["portions"] for r in result["remaining"]}
            unmet = {r["request_id"]: r["portions"] for r in result["unmet"]}
            for key, lot in lots.items():
                self.assertEqual(used_lots[key] + remaining[key], lot["portions"])
                self.assertGreaterEqual(remaining[key], 0)
            for key, request in requests.items():
                self.assertEqual(served[key] + unmet.get(key, 0), request["portions"])


if __name__ == "__main__":
    unittest.main()
