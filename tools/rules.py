"""Offline inventory, history and non-destructive rule restoration."""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FILES = ("words.json", "platforms.json", "industries.json", "t2s.json")
LOCK = ROOT / "data/rules.lock.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def load(ref=None):
    commit = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip() if ref else None
    raw = {n: git("show", commit + ":data/" + n) if commit else (ROOT / "data" / n).read_bytes()
           for n in FILES}
    w, p, i, _ = [json.loads(raw[n]) for n in FILES]
    version = w["meta"]["version"]
    if any(d["meta"]["version"] != version for d in (p, i)):
        raise ValueError("规则版本不一致")
    sources = {}
    for s in w["meta"]["sources"] + p["sources"]:
        if s["id"] in sources:
            raise ValueError("重复来源 " + s["id"])
        sources[s["id"]] = s
    rules = {}
    def add(scope, rows, cats):
        for r in rows:
            key = scope + "/" + r["id"]
            if key in rules:
                raise ValueError("重复规则 " + key)
            cat = cats.get(r["category"], {})
            ids = r.get("source_ids") or cat.get("source_ids", [])
            if not ids or not set(ids).issubset(sources):
                raise ValueError("规则缺少有效来源 " + key)
            rules[key] = dict(r, source_ids=ids, category_defaults=cat)
    cats = {c["id"]: c for c in w["categories"]}
    add("national", w["rules"], cats)
    add("platform", p["rules"], {c["id"]: c for c in p["categories"]})
    for profile in i["industries"]:
        add(profile["id"], profile["extra_rules"], cats)
    manifest = dict(version=version, rules=len(rules), sources=len(sources),
                    sha256={k: hashlib.sha256(v).hexdigest() for k, v in raw.items()})
    return dict(commit=commit, raw=raw, manifest=manifest, rules=rules, sources=sources,
                settings=dict(context=w.get("context"), platforms=p["platforms"],
                              industries=[{k: v for k, v in a.items() if k != "extra_rules"}
                                          for a in i["industries"]], t2s=manifest["sha256"]["t2s.json"]))


def state(row, day):
    start = row.get("effective_from") or row.get("effective")
    end = row.get("effective_to")
    if end:
        last = date.fromisoformat(end)
        if start and date.fromisoformat(start + "-01" if len(start) == 7 else start) > last:
            raise ValueError("无效有效期 " + row["id"])
        if last < day:
            return "expired"
    if not start:
        return "unknown"
    if len(start) == 7:
        date.fromisoformat(start + "-01")
        if day.isoformat()[:7] == start:
            return "month_only"
        return "future" if start > day.isoformat()[:7] else "started"
    first = date.fromisoformat(start)
    return "future" if first > day else "started"


def audit(pack, day, days):
    if days <= 0:
        raise ValueError("复核周期必须为正数")
    rows = []
    for key, source in pack["sources"].items():
        url = urlsplit(source["url"])
        if url.scheme not in ("https", "http") or not url.hostname:
            raise ValueError("无效来源网址 " + key)
        verified = source.get("last_verified_at")
        age = (day - date.fromisoformat(verified)).days if verified else None
        review = "unverified" if age is None or age < 0 else "due" if age >= days else "recent"
        affected = [k for k, r in pack["rules"].items() if key in r["source_ids"]]
        rows.append(dict(source=source, timing=state(source, day), review=review, rules=affected))
    windows = {k: state(r, day) for k, r in pack["rules"].items()
               if r.get("effective_from") or r.get("effective_to")}
    return dict(as_of=day.isoformat(), inventory=pack["manifest"], rule_windows=windows,
                timing=Counter(x["timing"] for x in rows), reviews=Counter(x["review"] for x in rows),
                sources=rows)


def changes(a, b):
    return {k: dict(before=a.get(k), after=b.get(k)) for k in sorted(a.keys() | b.keys())
            if k not in a or k not in b or a[k] != b[k]}


def diff(old, new):
    a, b = old["rules"], new["rules"]
    return dict(base=old["commit"], before=old["manifest"], after=new["manifest"],
                added=sorted(b.keys()-a.keys()), removed=sorted(a.keys()-b.keys()),
                modified={k: changes(a[k], b[k]) for k in sorted(a.keys() & b.keys()) if a[k] != b[k]},
                sources=changes(old["sources"], new["sources"]),
                settings=changes(old["settings"], new["settings"]))


def restore(pack, dest):
    if pack["commit"] and git("ls-tree", "--name-only", pack["commit"], "data/rules.lock.json").strip():
        historical = json.loads(git("show", pack["commit"] + ":data/rules.lock.json"))
        if historical != pack["manifest"]:
            raise ValueError("历史锁文件与规则不一致")
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "data").mkdir()
    (dest / "cli").mkdir()
    for n, data in pack["raw"].items():
        (dest / "data" / n).write_bytes(data)
    shutil.copyfile(ROOT / "cli/adcheck.py", dest / "cli/adcheck.py")
    result = dict(commit=pack["commit"], inventory=pack["manifest"], directory=str(dest.resolve()))
    (dest / "snapshot.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    subprocess.run([sys.executable, str(dest / "cli/adcheck.py"), "--version"], check=True,
                   stdout=subprocess.PIPE)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("lock", "check", "audit", "diff", "restore"):
        sub = commands.add_parser(name)
        if name in ("diff", "restore"):
            sub.add_argument("ref")
        if name == "restore":
            sub.add_argument("directory", type=Path)
        if name == "audit":
            sub.add_argument("--as-of", type=date.fromisoformat, default=date.today())
            sub.add_argument("--days", type=int, default=180)
    args = parser.parse_args()
    if args.command == "restore":
        result = restore(load(args.ref), args.directory)
    else:
        pack = load()
        if args.command == "diff":
            result = diff(load(args.ref), pack)
        elif args.command == "audit":
            result = audit(pack, args.as_of, args.days)
        else:
            result = pack["manifest"]
            audit(pack, date.today(), 180)
            if args.command == "lock":
                LOCK.write_bytes((json.dumps(result, indent=2) + "\n").encode())
            elif json.loads(LOCK.read_bytes()) != result:
                raise ValueError("规则与锁文件不一致，请先核对 diff 再运行 lock")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
