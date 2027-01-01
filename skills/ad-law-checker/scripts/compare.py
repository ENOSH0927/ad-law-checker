"""Compare two drafts with the same local rules. Never edit the inputs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

CLI = Path(__file__).with_name("adcheck.py")


def scan(options, path=None, text=None):
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(CLI), "--format", "json",
         "--file", str(Path(path).resolve()) if path else "-", *options],
        input=text.encode("utf8") if text is not None else b"",
        stdout=subprocess.PIPE,
    )
    if proc.returncode:
        raise SystemExit(proc.returncode)
    return json.loads(proc.stdout)


def counts(report):
    return Counter((scope, m["rule_id"], m["text"], m["level"], m["confidence"], m["review_required"], m.get("normalized_text", m["text"]))
                   for scope in ("matches", "platform_matches") for m in report.get(scope) or [])


def entries(items):
    return [dict(scope=k[0], rule_id=k[1], text=k[2], level=k[3], confidence=k[4],
                 review_required=k[5], count=v) for k, v in sorted(items.items())]


def compare(before, after):
    removed, added = before - after, after - before
    remaining = before & after
    changed = []
    for old in removed:
        for new in added:
            if old[:2] != new[:2] or old[-1] != new[-1]:
                continue
            n = min(removed[old], added[new])
            if n:
                removed[old] -= n
                added[new] -= n
                remaining[new] += n
                changed.append(dict(scope=new[0], rule_id=new[1], original=old[2],
                                    revised=new[2], canonical=new[-1], count=n,
                                    review_before=old[5], review_after=new[5]))
    def totals(items):
        result = Counter()
        for key, value in items.items():
            result[key[:2]] += value
        return result
    a, b = totals(before), totals(after)
    delta = [dict(scope=k[0], rule_id=k[1], before=a[k], after=b[k], delta=b[k]-a[k])
             for k in sorted(a.keys() | b.keys())]
    return dict(removed=entries(+removed), remaining=entries(remaining), added=entries(+added),
                changed=changed, rule_delta=delta)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*")
    parser.add_argument("--industry")
    parser.add_argument("--platform", action="append", default=[])
    parser.add_argument("--custom-rules", action="append", default=[])
    args = parser.parse_args()
    options = ["--industry", args.industry] if args.industry else []
    for flag, values in [("--platform", args.platform), ("--custom-rules", args.custom_rules)]:
        for value in values:
            options.extend([flag, value])
    if len(args.files) == 2:
        reports = [scan(options, path=f) for f in args.files]
    elif not args.files:
        try:
            obj = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
            pair = [obj[k] for k in ("before", "after")]
        except (ValueError, KeyError, TypeError):
            parser.error("请输入包含 before 和 after 的 UTF-8 JSON 对象")
        if not all(isinstance(t, str) and t.strip() for t in pair):
            parser.error("原稿和修改稿都需要非空文本")
        reports = [scan(options, text=t) for t in pair]
    else:
        parser.error("请同时提供原稿和修改稿路径")
    before, after = map(counts, reports)
    result = dict(version=reports[0]["tool"]["version"], industry=args.industry,
                  platforms=[p["id"] for p in reports[0].get("platforms_checked") or []],
                  before=sum(before.values()), after=sum(after.values()),
                  **compare(before, after))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
