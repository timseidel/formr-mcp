"""Copy the formr recipes from the website repo into the skill.

The recipes' source is the website repo (formr/patterns/<slug>.qmd, published at
https://timseidel.github.io/website/formr/). This writes them to
skills/formr/references/patterns/<slug>.md and regenerates the pattern table in
skills/formr/SKILL.md. Run before a release:

    python scripts/sync_patterns.py [path/to/website]   # default: ../website
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "formr"
DEST = SKILL / "references" / "patterns"
START, END = "<!-- patterns:start -->", "<!-- patterns:end -->"


def split(text: str) -> tuple[dict, str]:
    m = re.match(r"---\n(.*?)\n---\n+", text, re.S)
    if not m:
        raise ValueError("no front matter")
    meta = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        meta[key.strip()] = value
    return meta, text[m.end():]


def main() -> None:
    website = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "website"
    source = website / "formr" / "patterns"
    recipes = sorted(source.glob("*.qmd"))
    if not recipes:
        sys.exit(f"No recipes in {source}")

    rows, written = [], set()
    for f in recipes:
        meta, body = split(f.read_text(encoding="utf-8"))
        head = f"# {meta['title']}\n\n"
        if meta.get("verified"):
            head += (f"_Last verified on the formr engine: {meta['verified']}"
                     f"{', formr ' + meta['formr-version'] if meta.get('formr-version') else ''}._\n\n")
        (DEST / f"{f.stem}.md").write_text(head + body, encoding="utf-8")
        written.add(f"{f.stem}.md")
        rows.append(f"| `{f.stem}.md` | {meta['description']} |")

    for old in DEST.glob("*.md"):
        if old.name not in written:
            old.unlink()
            print(f"removed {old.name} (no longer on the website)")

    table = "\n".join(["| Pattern (`references/patterns/…`) | Solves |",
                       "|---------|--------|", *rows])
    skill_md = SKILL / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8")
    if START not in text or END not in text:
        sys.exit(f"{skill_md} needs {START} … {END} around the pattern table")
    pre, rest = text.split(START, 1)
    _, post = rest.split(END, 1)
    skill_md.write_text(f"{pre}{START}\n{table}\n{END}{post}", encoding="utf-8")
    print(f"synced {len(recipes)} recipes from {source}")


if __name__ == "__main__":
    main()
