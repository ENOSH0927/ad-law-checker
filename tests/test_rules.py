from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import rules


class RuleGovernanceTest(unittest.TestCase):
    def test_lock_and_coverage(self):
        pack = rules.load()
        self.assertEqual(pack["manifest"], json.loads(rules.LOCK.read_bytes()))
        report = rules.audit(pack, date.today(), 180)
        linked = {k for s in report["sources"] for k in s["rules"]}
        self.assertEqual(linked, set(pack["rules"]))

    def test_windows(self):
        day = date(2027, 1, 1)
        for row, expected in [
            ({}, "unknown"), ({"effective": "2027-01"}, "month_only"),
            ({"effective": "2027-01-02"}, "future"),
            ({"effective_from": "2026-01-01", "effective_to": "2027-01-01"}, "started"),
            ({"effective_to": "2026-12-31"}, "expired")]:
            self.assertEqual(rules.state(row, day), expected)
        with self.assertRaises(ValueError):
            rules.state(dict(id="x", effective="2026-02-01", effective_to="2026-01-01"), day)

    def test_diff(self):
        old = rules.load()
        new = deepcopy(old)
        key = next(iter(new["rules"]))
        new["rules"][key]["level"] = "changed"
        new["rules"]["new"] = {}
        result = rules.diff(old, new)
        self.assertEqual(result["added"], ["new"])
        self.assertEqual(result["modified"][key]["level"]["after"], "changed")

    def test_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "snapshot"
            pack = rules.load()
            rules.restore(pack, dest)
            for name, raw in pack["raw"].items():
                self.assertEqual((dest / "data" / name).read_bytes(), raw)
            with self.assertRaises(FileExistsError):
                rules.restore(pack, dest)
