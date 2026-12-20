"""Pull participant data to files.

Policy (see skills/formr/SKILL.md): only test sessions by default; real participants
only with include_real=True, which agents use after asking the user. Data goes to
CSV files in formr/<run>/data/ (gitignored). The tool result is a summary: counts
and column names, no values. Every pull is logged to formr/access.log.

The folder holds what the last pull said: a CSV of a survey this pull covers but has
no rows for is removed if the server still has rows for it (they are real sessions'
rows from an earlier pull, and can be pulled again), and reported if it has none.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

from formr_mcp.client import FormrClient
from formr_mcp.utils import run_dir, workspace


def _write_csv(path: Path, rows: list[dict]) -> list[str]:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    if "session" in cols:
        cols.remove("session")
        cols.insert(0, "session")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return cols


def log_access(run: str, what: str) -> None:
    line = f"{dt.datetime.now().isoformat(timespec='seconds')}\t{run}\t{what}\n"
    with open(workspace() / "access.log", "a", encoding="utf-8") as f:
        f.write(line)


async def pull_results(client: FormrClient, name: str, include_real: bool = False,
                       surveys: list[str] | None = None,
                       items: list[str] | None = None) -> str:
    test_codes = {s["session"] for s in await client.list_sessions(name, testing=True)}
    n_real = len(await client.list_sessions(name, testing=False))

    results = await client.get_results(name, surveys=surveys, items=items)
    out = run_dir(name, create=True) / "data"
    out.mkdir(exist_ok=True)

    lines = []
    total = 0
    written: set[str] = set()
    on_server: dict[str, int] = {}
    for survey, rows in sorted(results.items()):
        if not isinstance(rows, list):
            continue
        on_server[survey] = len(rows)
        if not include_real:
            rows = [r for r in rows if r.get("session") in test_codes]
        if not rows:
            continue
        path = out / f"{survey}.csv"
        cols = _write_csv(path, rows)
        written.add(path.name)
        total += len(rows)
        shown = ", ".join(cols[:12]) + (f", … (+{len(cols) - 12})" if len(cols) > 12 else "")
        lines.append(f"  {path}: {len(rows)} rows; columns: {shown}")

    # Files of an earlier pull that this one covers but did not write. Without this, a
    # test-only pull would leave an earlier real-data pull's file in place and call the
    # folder "test sessions only".
    removed, left = [], []
    for path in sorted(out.glob("*.csv")):  # only files in data/, never a path built from input
        if path.name in written or (surveys and path.stem not in surveys):
            continue
        if on_server.get(path.stem):  # rows exist, none in this pull: real sessions only
            path.unlink()
            removed.append(path.name)
        else:  # nothing on the server to pull it from again: not ours to delete
            left.append(path.name)

    scope = "test + REAL sessions" if include_real else "test sessions only"
    log_access(name, f"pull_results scope={scope} rows={total} surveys={surveys or 'all'}"
                     + (f" removed={','.join(removed)}" if removed else ""))

    head = [f"Run '{name}': {len(test_codes)} test session(s), {n_real} real session(s). "
            f"Pulled {scope}: {total} row(s)."]
    if not include_real and n_real:
        head.append(f"{n_real} real session(s) NOT included. Ask the user before pulling "
                    f"them (include_real=True).")
    if not lines:
        head.append("No matching rows; no files written.")
    if removed:
        head.append(f"Removed from {out} (an earlier pull's files with real sessions' rows, "
                    f"not part of this pull): {', '.join(removed)}.")
    if left:
        head.append(f"Not from this pull, left as they are (the server has no rows for them): "
                    f"{', '.join(left)}.")
    return "\n".join(head + lines)


async def session_overview(client: FormrClient, name: str) -> str:
    """Counts by position and test/real, plus the test session codes. No real codes."""
    sessions = await client.list_sessions(name)
    if not sessions:
        return f"Run '{name}': no sessions."
    by_pos: dict[tuple, dict[str, int]] = {}
    for s in sessions:
        unit = s.get("current_unit") or {}
        key = (s.get("position"), unit.get("type") or "?", unit.get("description") or "")
        kind = "test" if s.get("testing") else "real"
        state = "ended" if s.get("ended") else "active"
        d = by_pos.setdefault(key, {})
        d[f"{kind} {state}"] = d.get(f"{kind} {state}", 0) + 1
    n_test = sum(1 for s in sessions if s.get("testing"))
    lines = [f"Run '{name}': {len(sessions)} session(s) ({n_test} test, {len(sessions) - n_test} real)."]
    for (pos, typ, desc), counts in sorted(by_pos.items(), key=lambda kv: (kv[0][0] or 0)):
        c = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
        lines.append(f"  pos {pos} {typ}{' – ' + desc if desc else ''}: {c}")
    recent = [s["session"] for s in sessions if s.get("testing")][:5]
    if recent:
        lines.append("Most recent test session codes: " + ", ".join(recent))
    return "\n".join(lines)
