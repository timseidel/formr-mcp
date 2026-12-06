"""Copy the formr handbook's patterns from the website repo into the skill.

The patterns' source is the website repo (formr/patterns/<slug>.qmd, published at
https://timseidel.github.io/website/formr/). This writes them to
skills/formr/references/patterns/<slug>.md, copies a pattern's example run
(formr/patterns/<slug>/run.json, formr's run export format) to <slug>.run.json next to it,
regenerates the pattern table in skills/formr/SKILL.md, and copies the run-semantics spec
(formr/spec/run-semantics.md) to skills/formr/references/run-semantics.md. Run before a release:

    python scripts/sync_patterns.py [path/to/website]   # default: ../website
"""
import json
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
    patterns = sorted(source.glob("*.qmd"))
    if not patterns:
        sys.exit(f"No patterns in {source}")

    index_file = website / "formr" / "patterns.json"
    if not index_file.exists():
        sys.exit(f"No {index_file}: run the website build first (python scripts/build_pattern_index.py)")
    index = json.loads(index_file.read_text(encoding="utf-8"))
    levels = {p["slug"]: p["level"] for p in index["patterns"]}

    rows, written = [], set()
    for f in patterns:
        meta, body = split(f.read_text(encoding="utf-8"))
        head = f"# {meta['title']}\n\n"
        if meta.get("verified"):
            head += (f"_Last verified on the formr engine: {meta['verified']}"
                     f"{', formr ' + meta['formr-version'] if meta.get('formr-version') else ''}._\n\n")
        run = source / f.stem / "run.json"
        if run.exists():
            head += (f"_Example run: `{f.stem}.run.json` (next to this file). Copy it to "
                     "`formr/<run>/run.json` as a starting point; set `name` to the run's name._\n\n")
            (DEST / f"{f.stem}.run.json").write_text(run.read_text(encoding="utf-8"), encoding="utf-8")
            written.add(f"{f.stem}.run.json")
        (DEST / f"{f.stem}.md").write_text(head + body, encoding="utf-8")
        written.add(f"{f.stem}.md")
        mark = " (+ example run)" if run.exists() else ""
        rows.append(f"| `{f.stem}.md`{mark} | {levels.get(f.stem, '?')} | {meta['description']} |")

    for old in [*DEST.glob("*.md"), *DEST.glob("*.run.json")]:
        if old.name not in written:
            old.unlink()
            print(f"removed {old.name} (no longer on the website)")

    legend = ["Level = the widest data the pattern's R reads. Prefer the lowest level that solves",
              "the problem; each level up adds speed, timing and credential problems.", ""]
    legend += [f"- **{k}** {v['name']}: {v['scope']}" for k, v in index["levels"].items()]
    table = "\n".join([*legend, "", "| Pattern (`references/patterns/…`) | Level | Solves |",
                       "|---------|-------|--------|", *rows])
    skill_md = SKILL / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8")
    if START not in text or END not in text:
        sys.exit(f"{skill_md} needs {START} … {END} around the pattern table")
    pre, rest = text.split(START, 1)
    _, post = rest.split(END, 1)
    skill_md.write_text(f"{pre}{START}\n{table}\n{END}{post}", encoding="utf-8")
    print(f"synced {len(patterns)} patterns from {source}")

    # The run-semantics spec (website: formr/spec/), cited by analyze_run's warnings.
    spec = website / "formr" / "spec" / "run-semantics.md"
    if spec.exists():
        _, spec_body = split(spec.read_text(encoding="utf-8"))
        note = ("_Copied from the formr handbook (https://timseidel.github.io/website/formr/spec/"
                "run-semantics.md) by scripts/sync_patterns.py; edit it there. The conformance cases "
                "are at formr/spec/run-semantics.cases.json in that repo._\n\n")
        (SKILL / "references" / "run-semantics.md").write_text(note + spec_body, encoding="utf-8")
        print("synced references/run-semantics.md")


if __name__ == "__main__":
    main()
