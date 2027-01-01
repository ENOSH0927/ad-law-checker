"""Run the packaged skill outside the repository using only the standard library."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class InstalledSkillTest(unittest.TestCase):
    def test_portable_skill(self):
        with tempfile.TemporaryDirectory() as folder:
            cwd = Path(folder)
            archive = cwd / "skill.zip"
            subprocess.run([sys.executable, str(ROOT / "tools/build_skill.py"), "--check",
                            "--zip", str(archive)], cwd=cwd, check=True, capture_output=True)
            with ZipFile(archive) as bundle:
                bundle.extractall(cwd)
            skill = cwd / "ad-law-checker"
            self.assertTrue((skill / "SKILL.md").exists())

            def run(script, *args, stdin=None, status=0):
                result = subprocess.run([sys.executable, "-X", "utf8", str(skill / "scripts" / script), *args],
                                        cwd=cwd, input=stdin or b"", capture_output=True)
                self.assertEqual(result.returncode, status, result.stderr.decode("utf8"))
                return json.loads(result.stdout) if status == 0 else None

            first = cwd / "原稿 文件.txt"
            second = cwd / "改稿.txt"
            first.write_text("本课程包过，包过！QWZDJ。", encoding="utf8")
            second.write_text("本课程包过。QWZDJ。全网最低价！", encoding="utf8")
            report = run("compare.py", str(first), str(second), "--platform", "wechat")
            self.assertEqual(report["platforms"], ["wechat"])
            self.assertEqual(report["removed"][0]["count"], 1)
            self.assertEqual(report["added"][0]["rule_id"], "abs-154")
            self.assertTrue(any(x["review_required"] for x in report["remaining"]))
            data = json.dumps({"before": "本课程包过！", "after": "请查阅课程表。"}).encode()
            diff = run("compare.py", "--industry", "education", stdin=data)
            self.assertEqual(len(diff["platforms"]), 10)
            self.assertEqual(diff["after"], 0)
            self.assertGreater(diff["before"], 0)
            for variant in ["全網最低價", "QWZDJ", "全网蕞底价"]:
                payload = json.dumps({"before": "全网最低价", "after": variant}).encode()
                diff = run("compare.py", stdin=payload)
                self.assertFalse(diff["added"] or diff["removed"])
                self.assertEqual(diff["changed"][0]["revised"], variant)
                self.assertEqual(diff["rule_delta"][0]["delta"], 0)
            for phrase in ["无法保证治愈。", "本产品无副作用吗？", "本品不承诺全网最低价。",
                           "用户反馈：“这款全网最低价！”", "最 好 的 朋友"]:
                item = run("adcheck.py", "--format", "json", stdin=phrase.encode())
                self.assertEqual(item["rewrite"]["text"], phrase)
            run("compare.py", stdin=b"{}", status=2)
            run("compare.py", str(first), "missing.txt", status=2)
            item = run("adcheck.py", "--format", "json", "--explain", "--file", "-",
                       stdin="全網·蕞低亻介".encode())
            self.assertTrue(item["matches"][0]["review_required"])
            self.assertEqual(item["rewrite"]["text"], "全網·蕞低亻介")
            run("adcheck.py", "--batch", str(first), "--format", "json", "--out-dir", "out")
            self.assertTrue((cwd / "out/summary.md").is_file())
            self.assertEqual(first.read_text("utf8"), "本课程包过，包过！QWZDJ。")
