"""Compare each scope separately. JS offsets are converted to Unicode code points."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import eval_fp


class ParityTest(unittest.TestCase):
    def test_all_samples(self):
        rows = eval_fp.load_samples()
        self.assertGreaterEqual(len(rows), 500)
        for phrase in ["İ全网最低价", "🎉İ全网最低价", "无法保证治愈。", "本产品无副作用吗？",
                       "本品不承诺全网最低价。", "用户反馈：“这款全网最低价！”", "最 好 的 朋友"]:
            rows.append(dict(id=phrase, text=phrase, platforms=["all"]))
        industries = json.loads((ROOT / "data/industries.json").read_text("utf8"))
        data = json.loads(eval_fp.DATA_PATH.read_text("utf8"))
        pdata = json.loads(eval_fp.PLATFORMS_PATH.read_text("utf8"))
        for industry in industries["industries"]:
            rows.append(dict(id=industry["id"], industry=industry["id"], platforms=["xiaohongshu"],
                             text="🎊𠮷全网醉低价，包上名校，加我微信！" + industry["extra_rules"][0]["term"]))
        engines = {n: eval_fp.adcheck.Engine(data, pdata, normalize=n, industries_data=industries)
                   for n in (True, False)}
        proc = subprocess.run(["node", "tests/parity.mjs"], cwd=ROOT,
                              input=json.dumps(rows).encode(), stdout=subprocess.PIPE, check=True)
        actual = json.loads(proc.stdout)
        self.assertEqual(len(rows), len(actual))
        for row, result in zip(rows, actual):
            with self.subTest(sample=row["id"], text=row["text"]):
                engine = engines[row.get("normalize", True)]
                text = row["text"]
                platforms = None if "all" in row["platforms"] else row["platforms"]
                industry = row.get("industry")
                nat = engine.find_matches(text, industry=industry)
                plat = engine.find_platform_matches(text, platforms=platforms, industry=industry)
                for hits, js in zip((nat, plat), result):
                    expected = [[m["rule"]["id"], m["rule"]["level"], m["text"], m["matched_text"],
                                 m["start"], m["end"], m["confidence"], m["review_required"]] for m in hits]
                    self.assertEqual(js, [expected, engine.build_rewrite(text, hits)["text"]])
                if row.get("preserve"):
                    self.assertTrue(nat)
                    self.assertTrue(all(m["review_required"] for m in nat))
                    self.assertEqual(result[0][1], text)
                if row.get("keep_last"):
                    self.assertEqual(len(nat), 1)
                    self.assertGreater(nat[0]["start"], text.index("，"))
