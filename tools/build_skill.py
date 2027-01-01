"""Sync the installable Codex skill and optionally produce a portable zip."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "ad-law-checker"
COPIES = {"scripts/adcheck.py": "cli/adcheck.py"}
for rel in ("LICENSE", "THIRD_PARTY_NOTICES.md", "data/words.json", "data/platforms.json",
            "data/industries.json", "data/t2s.json", "vendor/opencc-js/LICENSE",
            "vendor/opencc-js/THIRD_PARTY_LICENSES.md", "vendor/opencc-js/VERSION.txt",
            "vendor/opencc-js/LICENSES/Apache-2.0.txt"):
    COPIES[rel] = rel
AUTHORED = ("SKILL.md", "agents/openai.yaml", "scripts/compare.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    for dest, source in COPIES.items():
        target = SKILL / dest
        data = (ROOT / source).read_bytes()
        if not target.is_file() or target.read_bytes() != data:
            if args.check:
                raise SystemExit(f"{dest} out of sync. Run python tools/build_skill.py")
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(data)
    for rel in AUTHORED:
        if not (SKILL / rel).is_file():
            raise SystemExit(f"Missing {rel}")
    if args.zip:
        with ZipFile(args.zip, "x", compression=ZIP_DEFLATED) as bundle:
            for rel in sorted([*COPIES, *AUTHORED]):
                bundle.write(SKILL / rel, SKILL.name + "/" + rel)
    print("Codex skill ready:", SKILL)


if __name__ == "__main__":
    main()
