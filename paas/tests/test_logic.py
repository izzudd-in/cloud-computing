#!/usr/bin/env python3
"""Tests of the scaling rule, the counters and the graph. No Docker, no cluster: a few seconds."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

PAAS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [PAAS, os.path.join(PAAS, "metering")]
import autoscale  # noqa: E402
import paas_meter  # noqa: E402

RULE = dict(min=2, max=5, up=20, down=12, hold=45)


class Scaling(unittest.TestCase):
    def test_up_at_once_to_what_the_rate_needs(self):
        self.assertEqual(autoscale.decide(2, RULE, 41, 41, False), 3)
        self.assertEqual(autoscale.decide(2, RULE, 95, 95, False), 5)
        self.assertEqual(autoscale.decide(2, RULE, 900, 900, False), 5, "not above max")

    def test_down_to_what_the_peak_needs_and_only_when_steady(self):
        self.assertEqual(autoscale.decide(5, RULE, 0, 0, True), 2)
        self.assertEqual(autoscale.decide(5, RULE, 10, 30, True), 3)
        self.assertEqual(autoscale.decide(5, RULE, 0, 0, False), 5, "changed less than `hold` ago")
        self.assertEqual(autoscale.decide(5, RULE, 0, 60, True), 5, "there was a peak within `hold`")
        self.assertEqual(autoscale.decide(5, RULE, 0, None, True), 5, "not enough history")
        self.assertEqual(autoscale.decide(2, RULE, 0, 0, True), 2, "not below min")

    def test_limits_without_a_measurement(self):
        self.assertEqual(autoscale.decide(1, RULE, None, None, False), 2)
        self.assertEqual(autoscale.decide(3, RULE, None, None, True), 3)

    def test_no_flapping(self):
        """at no steady rate does the loop undo its own change"""
        for rate in range(0, 130):
            for n in range(2, 6):
                a = autoscale.decide(n, RULE, rate, rate, True)
                b = autoscale.decide(a, RULE, rate, rate, True)
                self.assertFalse((a - n) * (b - a) < 0, f"{rate}/s: {n} -> {a} -> {b}")

    def test_rate_from_counters(self):
        m = autoscale.Meter()
        self.assertIsNone(m.feed("a", 100, 0), "the first value is not a rate")
        self.assertEqual(m.feed("a", 140, 2), 20)
        self.assertIsNone(m.feed("b", 3, 4), "another router: a new count")
        self.assertEqual(m.feed("b", 23, 6), 10)
        self.assertIsNone(m.feed("b", 5, 8), "a count that went down is not a rate")
        self.assertEqual(m.mean(10, 8), 15)
        self.assertIsNone(m.peak(45, 8), "less than 45 s of history")


class Counting(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        paas_meter.STATE = os.path.join(self.tmp.name, "meter.json")

    def grown(self, totals, born=None):
        with paas_meter.State() as st:
            return st.grown("requests", totals, born)

    def test_nothing_twice_and_nothing_lost(self):
        self.assertEqual(self.grown({"r1": 500}, {"r1": 0}), {"r1": 0}, "first round: from before metering")
        self.assertEqual(self.grown({"r1": 520}, {"r1": 0}), {"r1": 20})
        self.assertEqual(self.grown({"r1": 520}, {"r1": 0}), {"r1": 0})
        self.assertEqual(self.grown({}), {}, "r1 can't be read in this round")
        self.assertEqual(self.grown({"r1": 530, "r2": 7}, {"r1": 0, "r2": 9e12}), {"r1": 10, "r2": 7}, "r2 is new")
        self.assertEqual(self.grown({"r2": 3}, {"r2": 9e12}), {"r2": 3}, "r2 started again from 0")
        self.assertEqual(self.grown({"r0": 90}, {"r0": 0}), {"r0": 0}, "older than the metering, seen late")

    def test_a_failed_round_changes_nothing(self):
        self.grown({"r1": 1}, {"r1": 0})
        with self.assertRaises(RuntimeError), paas_meter.State() as st:
            st.grown("requests", {"r1": 50})
            raise RuntimeError
        self.assertEqual(self.grown({"r1": 50}), {"r1": 49})

    def test_customer_names_are_one_word(self):
        c = {"workspace": "Alpha  Bakery & Söhne\n", "customer_id": "0a1b2c3d-4e5f"}
        self.assertEqual(paas_meter.label(c), "alpha-bakery-s-hne-0a1b2c3d")
        self.assertEqual(paas_meter.label(dict(c, workspace="店")), "customer-0a1b2c3d")


class Files(unittest.TestCase):
    def test_metrics_json(self):
        """what the assignment asks for is in the configuration, and every command exists"""
        root = os.path.dirname(PAAS)
        with open(os.path.join(root, "provider/metering/metrics.json")) as f:
            names = {m["name"] for m in json.load(f)["metrics"]}
        self.assertLessEqual({"vm-hours", "container-vcpu", "tunnel-hours", "app-hours", "app-requests", "customer-requests"}, names)

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/s.csv", "w") as f:
                f.write("time,app,requests_per_second,replicas,hosts,event\n" + "".join(
                    f"{1000 + 2 * i},saas,{'' if i == 0 else i % 50},{2 + i // 40},{2},\n" for i in range(100)))
            with open(d + "/t.csv", "w") as f:
                f.write("second,responses,failures\n1010,20,0\n1012,30,1\n")
            cmd = [sys.executable, PAAS + "/graph.py", "--scaling", d + "/s.csv", "--load", d + "/t.csv", "-o", d + "/g.svg", "--app"]
            r = subprocess.run(cmd + ["saas"], capture_output=True, text=True)
            self.assertIn("replicas 2-4, hosts 2-2, 1 failed", r.stdout, r.stderr)
            import xml.dom.minidom
            xml.dom.minidom.parse(d + "/g.svg")
            self.assertNotEqual(subprocess.run(cmd + ["other"], capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
