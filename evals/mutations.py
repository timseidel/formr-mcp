"""Mutation eval for the static checks (analyze_run + the upload validator).

Takes runs that work on the engine (the eval reference solutions and the handbook's pattern
runs), plants one known bug at a time, and checks whether the static layer reports it.

Three kinds of mutants:

- static:     a bug a static check can see for certain. The mutant counts as detected when
              the finding category the bug should produce appears (more often than in the
              clean run). These give the detection rate.
- gap:        a real bug that no static check is expected to see (off-by-one comparison,
              negated condition, ...). Reported to show what only scenarios can catch, and
              as material for the repair eval.
- equivalent: a change that is NOT a bug (consistent rename, shifted positions, isTRUE
              wrapper, ...). Any new finding is a false alarm.

Findings on the clean runs themselves are listed too: those runs pass on the engine, so an
error there is a false positive, and every warning needs a look.

    uv run python evals/mutations.py                          # report to stdout
    uv run python evals/mutations.py --out evals/mutations-report.md
    uv run python evals/mutations.py --corpus '../some/runs/*.json'   # add runs
    uv run python evals/mutations.py --write-mutants /tmp/mutants      # for the repair eval
"""
from __future__ import annotations

import argparse
import copy
import glob
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from formr_mcp import analysis  # noqa: E402
from formr_mcp.validation import validate_structure  # noqa: E402

DEFAULT_CORPUS = [
    str(ROOT / "evals/tasks/*/reference.json"),
    str(ROOT.parent / "website/formr/patterns/*/*run.json"),
]
PER_OPERATOR = 2  # mutants per operator per run, so long runs don't dominate
SEED = 1

# ── R syntax check, cached (the same expressions recur across mutants) ──────────────
_orig_validate = analysis._validate_r_syntax
_r_cache: dict[str, str | None] = {}


def _cached_validate(expressions: list[str]) -> dict[str, str | None]:
    todo = [e for e in expressions if e not in _r_cache]
    if todo:
        _r_cache.update(_orig_validate(todo))
    return {e: _r_cache.get(e) for e in expressions}


analysis._validate_r_syntax = _cached_validate

# ── Finding categories ──────────────────────────────────────────────────────────────
_CATEGORIES = [
    ("missing_survey", r"^Survey '.*' referenced in"),
    ("missing_item", r"^Item '.*' referenced from survey"),
    ("dangling_target", r"targets if_true=|'if_true'=\d+ does not match"),
    ("first_unit_page", r"first unit \(position|starts with a"),
    ("wait_body", r"Wait body"),
    ("unreachable", r"appears unreachable"),
    ("empty_calculate", r"^Calculate item"),
    ("undefined_choice_list", r"[Cc]hoice.list '.*' .*not defined"),
    ("missing_choices", r"requires 'choices'"),
    ("assign_in_condition", r"assignment \(=\)"),
    ("number_no_range", r"has no min/max"),
    ("r_syntax", r"^R syntax error"),
    ("empty_expr", r"Empty or whitespace-only"),
    ("legacy_setting", r"use_paging|page_items|use_material_design"),
    ("item_name", r"invalid name|name is reserved|duplicate name"),
    ("if_true_type", r"'if_true' must be an integer"),
    ("duplicate_position", r"Duplicate position"),
]
_RULE_RE = re.compile(r"\(run-semantics (R-[A-Z]+-\d+)\)")


def categorize(message: str) -> str:
    m = _RULE_RE.search(message)
    if m:
        return m.group(1)
    for cat, rx in _CATEGORIES:
        if re.search(rx, message):
            return cat
    return "uncategorized"


def findings(structure: dict) -> list[tuple[str, str, str]]:
    """(category, severity, message) for analyze_run's checks and the upload validator."""
    out = [(categorize(f["message"]), f["severity"], f["message"])
           for f in analysis.analyze_structure(structure)]
    out += [(categorize(m), "upload", m) for m in validate_structure(structure)]
    return out


# ── Structure helpers ───────────────────────────────────────────────────────────────
SKIPS = {"SkipForward", "SkipBackward", "Branch"}
AUTOMATED = {"SkipForward", "SkipBackward", "Branch", "Email", "PushMessage", "Shuffle"}


def units(s: dict) -> list[dict]:
    return sorted((u for u in s.get("units", []) if isinstance(u, dict)), key=lambda u: u.get("position", 0))


def surveys(s: dict) -> dict[str, dict]:
    return {u["survey_data"]["name"]: u["survey_data"] for u in units(s)
            if u.get("type") == "Survey" and isinstance(u.get("survey_data"), dict)
            and u["survey_data"].get("name")}


def items(sd: dict) -> list[dict]:
    return [i for i in sd.get("items") or [] if isinstance(i, dict)]


def text_fields(s: dict) -> Iterator[tuple[dict, str, str]]:
    """(container, key, kind) for every field that holds R code (or text with inline R)."""
    for u in units(s):
        t = u.get("type")
        if t in SKIPS and isinstance(u.get("condition"), str):
            yield u, "condition", "condition"
        if t in ("Pause", "Wait") and isinstance(u.get("relative_to"), str):
            yield u, "relative_to", "relative_to"
        if t in ("Page", "Endpage", "Pause", "Email") and isinstance(u.get("body"), str):
            yield u, "body", "body"
        if t == "External" and isinstance(u.get("address"), str) and not u["address"].startswith("http"):
            yield u, "address", "address"
        if t == "Email" and isinstance(u.get("subject"), str):
            yield u, "subject", "subject"
        if t == "Survey" and isinstance(u.get("survey_data"), dict):
            for i in items(u["survey_data"]):
                for k in ("showif", "value", "label"):
                    if isinstance(i.get(k), str) and i[k].strip():
                        yield i, k, k


def find_unit(s: dict, pos: int) -> dict:
    return next(u for u in s["units"] if u.get("position") == pos)


def self_completing(sd: dict) -> bool:
    types = [i.get("type") for i in items(sd)]
    no_input = {"calculate", "server", "referrer", "ip", "random"}
    return any(t in no_input for t in types) and all(t in no_input | {"submit"} for t in types)


R_RESERVED = {"if", "else", "repeat", "while", "function", "for", "next", "break", "in", "TRUE", "FALSE",
              "NULL", "Inf", "NaN", "NA"}


def typo(word: str, taken: set[str]) -> str:
    taken = taken | R_RESERVED
    for cand in (word[:-1], word[0] + word[2:] if len(word) > 2 else word + "s", word + "s", word + "_1"):
        if len(cand) >= 2 and cand not in taken and cand != word:
            return cand
    return word + "_typo"


# ── Mutants ─────────────────────────────────────────────────────────────────────────
@dataclass
class Mutant:
    op: str
    kind: str  # static | gap | equivalent
    what: str
    structure: dict
    expect: set[str] = field(default_factory=set)


Op = Callable[[dict], Iterator[Mutant]]
OPERATORS: list[tuple[str, str, Op]] = []


def operator(name: str, kind: str):
    def deco(fn: Op) -> Op:
        OPERATORS.append((name, kind, fn))
        return fn
    return deco


def mutate(s: dict, fn: Callable[[dict], str | None]) -> tuple[dict, str] | None:
    m = copy.deepcopy(s)
    what = fn(m)
    return (m, what) if what else None


def dollar_refs(s: dict) -> list[tuple[int, str, str, str]]:
    """(field index, kind, survey, item) for every survey$item in an R field."""
    names = surveys(s)
    out = []
    for idx, (c, k, kind) in enumerate(text_fields(s)):
        for m in re.finditer(r"\b(\w+)\$(\w+)\b", c[k]):
            if m.group(1) in names:
                out.append((idx, kind, m.group(1), m.group(2)))
    return out


def nth_field(s: dict, idx: int) -> tuple[dict, str]:
    c, k, _ = list(text_fields(s))[idx]
    return c, k


# static ----------------------------------------------------------------------------
@operator("survey_typo", "static")
def op_survey_typo(s):
    names = set(surveys(s))
    for idx, kind, sv, it in dollar_refs(s):
        def f(m, idx=idx, sv=sv, it=it):
            c, k = nth_field(m, idx)
            bad = typo(sv, names)
            c[k] = c[k].replace(f"{sv}${it}", f"{bad}${it}", 1)
            return f"{kind}: {sv}${it} → {bad}${it}"
        r = mutate(s, f)
        if r:
            yield Mutant("survey_typo", "static", r[1], r[0], {"missing_survey"})


@operator("item_typo", "static")
def op_item_typo(s):
    svs = surveys(s)
    for idx, kind, sv, it in dollar_refs(s):
        names = {i.get("name") for i in items(svs[sv])}
        if it not in names:
            continue
        def f(m, idx=idx, sv=sv, it=it, names=names):
            c, k = nth_field(m, idx)
            bad = typo(it, names | {"created", "modified", "ended", "expired"})
            c[k] = re.sub(rf"\b{sv}\${it}\b", f"{sv}${bad}", c[k], count=1)
            return f"{kind}: {sv}${it} → {sv}${bad}"
        r = mutate(s, f)
        if r:
            yield Mutant("item_typo", "static", r[1], r[0], {"missing_item"})


@operator("eq_to_assign", "static")
def op_eq_to_assign(s):
    for u in units(s):
        if u.get("type") in SKIPS and "==" in str(u.get("condition", "")):
            p = u["position"]
            def f(m, p=p):
                v = find_unit(m, p)
                old = v["condition"]
                v["condition"] = old.replace("==", "=", 1)
                return f"condition at {p}: `{old.strip()[:60]}` → `{v['condition'].strip()[:60]}`"
            r = mutate(s, f)
            yield Mutant("eq_to_assign", "static", r[1], r[0], {"assign_in_condition", "r_syntax"})


@operator("dangling_if_true", "static")
def op_dangling(s):
    top = max((u["position"] for u in units(s) if isinstance(u.get("position"), int)), default=0)
    for u in units(s):
        if u.get("type") in SKIPS and isinstance(u.get("if_true"), int):
            p = u["position"]
            def f(m, p=p):
                v = find_unit(m, p)
                old, v["if_true"] = v["if_true"], top + 10
                return f"if_true at {p}: {old} → {top + 10} (no unit there)"
            r = mutate(s, f)
            yield Mutant("dangling_if_true", "static", r[1], r[0], {"dangling_target"})


@operator("loop_target_off_by_one", "static/gap")
def op_loop_target(s):
    order = [u["position"] for u in units(s)]
    for u in units(s):
        t, p = u.get("if_true"), u["position"]
        if u.get("type") != "SkipBackward" or not isinstance(t, int) or t not in order:
            continue
        nxt = order[order.index(t) + 1]
        if nxt > p:
            continue
        body = [find_unit(s, q) for q in order if nxt <= q <= p]
        blocking = any(b.get("type") not in AUTOMATED for b in body)
        def f(m, p=p, t=t, nxt=nxt):
            find_unit(m, p)["if_true"] = nxt
            return f"SkipBackward at {p} loops to {nxt} instead of {t}"
        r = mutate(s, f)
        if blocking:  # a wrong but still blocking loop: only scenarios can tell
            yield Mutant("loop_target_off_by_one", "gap", r[1], r[0])
        else:
            yield Mutant("loop_target_off_by_one", "static", r[1], r[0], {"R-EXEC-3"})


@operator("pause_to_wait", "static")
def op_pause_to_wait(s):
    us = units(s)
    for i, u in enumerate(us):
        if u.get("type") == "Pause" and i > 0 and us[i - 1].get("type") == "Survey" and i + 1 < len(us):
            p, nxt = u["position"], us[i + 1]["position"]
            def f(m, p=p, nxt=nxt):
                v = find_unit(m, p)
                v["type"], v["body"] = "Wait", nxt
                return f"Pause at {p} (right after a Survey) → Wait with body {nxt}"
            r = mutate(s, f)
            yield Mutant("pause_to_wait", "static", r[1], r[0], {"R-WAIT-1"})


@operator("remove_final_page", "static")
def op_remove_final(s):
    us = units(s)
    if len(us) > 1 and us[-1].get("type") in ("Page", "Endpage"):
        p = us[-1]["position"]
        def f(m):
            m["units"] = [u for u in m["units"] if u.get("position") != p]
            return f"removed the final Endpage at {p}"
        r = mutate(s, f)
        yield Mutant("remove_final_page", "static", r[1], r[0], {"R-MOVE-2", "dangling_target"})


@operator("swap_last_two", "static")
def op_swap_last(s):
    us = units(s)
    if len(us) > 2 and us[-1].get("type") in ("Page", "Endpage") and us[-2].get("type") not in ("Page", "Endpage"):
        a, b = us[-2]["position"], us[-1]["position"]
        def f(m):
            ua, ub = find_unit(m, a), find_unit(m, b)
            ua["position"], ub["position"] = b, a
            return f"Endpage moved before the {ua.get('type')} (positions {a}/{b} swapped)"
        r = mutate(s, f)
        yield Mutant("swap_last_two", "static", r[1], r[0], {"unreachable", "R-MOVE-2"})


_COUNT_CMP = re.compile(r"^\s*(?:isTRUE\(\s*)?((?:nrow|length|sum)\(.*\))\s*(?:>=|>|<=|<|==|!=)\s*\d+\s*\)?\s*$")


@operator("count_without_comparison", "static")
def op_count(s):
    for u in units(s):
        m0 = _COUNT_CMP.match(str(u.get("condition", ""))) if u.get("type") in SKIPS else None
        if m0 and analysis._single_call(m0.group(1)):
            p, call = u["position"], m0.group(1)
            def f(m, p=p, call=call):
                v = find_unit(m, p)
                old, v["condition"] = v["condition"], call
                return f"condition at {p}: `{old.strip()}` → `{call}`"
            r = mutate(s, f)
            yield Mutant("count_without_comparison", "static", r[1], r[0], {"R-SKIP-5"})


_COL_CMP = re.compile(r"^\s*(?:isTRUE\(\s*)?(\w+\$\w+)\s*==\s*(?:1|TRUE)\s*\)?\s*$")


@operator("bare_column_condition", "static")
def op_bare_column(s):
    for u in units(s):
        m0 = _COL_CMP.match(str(u.get("condition", ""))) if u.get("type") in SKIPS else None
        if m0:
            p, col = u["position"], m0.group(1)
            def f(m, p=p, col=col):
                v = find_unit(m, p)
                old, v["condition"] = v["condition"], col
                return f"condition at {p}: `{old.strip()}` → `{col}`"
            r = mutate(s, f)
            yield Mutant("bare_column_condition", "static", r[1], r[0], {"R-SKIP-4"})


@operator("choice_list_typo", "static")
def op_choice_list_typo(s):
    for sd in surveys(s).values():
        for i in items(sd):
            if i.get("choice_list") and not i.get("choices"):
                sv, nm = sd["name"], i["name"]
                def f(m, sv=sv, nm=nm):
                    it = next(x for x in items(surveys(m)[sv]) if x.get("name") == nm)
                    old = it["choice_list"]
                    it["choice_list"] = typo(old, set())
                    return f"item {nm} in {sv}: choice_list {old} → {it['choice_list']}"
                r = mutate(s, f)
                yield Mutant("choice_list_typo", "static", r[1], r[0], {"undefined_choice_list"})


@operator("drop_choices", "static")
def op_drop_choices(s):
    for sd in surveys(s).values():
        used = {i.get("choice_list") for i in items(sd)
                if not i.get("choices") and isinstance(i.get("choice_list"), str)}
        for i in items(sd):
            if i.get("choices") and str(i.get("type", "")).startswith("mc") and \
                    (i.get("choice_list") or i.get("name")) not in used:
                sv, nm = sd["name"], i["name"]
                def f(m, sv=sv, nm=nm):
                    it = next(x for x in items(surveys(m)[sv]) if x.get("name") == nm)
                    it.pop("choices")
                    it.pop("choice_list", None)
                    return f"item {nm} ({it.get('type')}) in {sv}: choices removed"
                r = mutate(s, f)
                yield Mutant("drop_choices", "static", r[1], r[0], {"missing_choices", "undefined_choice_list"})


@operator("unbalanced_paren", "static")
def op_paren(s):
    for idx, (c, k, kind) in enumerate(text_fields(s)):
        # the last ')' outside comments and strings, else removing it changes nothing
        code = re.sub(r"#[^\n]*|\"[^\"\n]*\"|'[^'\n]*'", lambda x: " " * len(x.group(0)), c[k]) \
            if kind in ("condition", "value", "showif", "relative_to") else ""
        if ")" in code:
            def f(m, idx=idx, kind=kind, j=code.rfind(")")):
                c2, k2 = nth_field(m, idx)
                old = c2[k2]
                c2[k2] = old[:j] + old[j + 1:]
                return f"{kind}: removed the last ')' from `{old.strip()[:60]}`"
            r = mutate(s, f)
            yield Mutant("unbalanced_paren", "static", r[1], r[0], {"r_syntax"})


@operator("duplicate_item_name", "static")
def op_dup(s):
    for sd in surveys(s).values():
        its = [i for i in items(sd) if i.get("type") not in ("submit",)]
        if len(its) >= 2:
            sv, a, b = sd["name"], its[0]["name"], its[1]["name"]
            def f(m, sv=sv, a=a, b=b):
                it = next(x for x in items(surveys(m)[sv]) if x.get("name") == b)
                it["name"] = a
                return f"item {b} in {sv} renamed to {a} (already taken)"
            r = mutate(s, f)
            yield Mutant("duplicate_item_name", "static", r[1], r[0], {"item_name"})


@operator("dotted_item_name", "static")
def op_dotted(s):
    for sd in surveys(s).values():
        for i in items(sd):
            nm = i.get("name", "")
            if nm and i.get("type") not in ("submit", "note"):
                sv = sd["name"]
                def f(m, sv=sv, nm=nm):
                    it = next(x for x in items(surveys(m)[sv]) if x.get("name") == nm)
                    it["name"] = re.sub(r"_?(\d+)$", r".\1", nm) if re.search(r"\d$", nm) else nm + ".1"
                    return f"item {nm} in {sv} renamed to {it['name']}"
                r = mutate(s, f)
                yield Mutant("dotted_item_name", "static", r[1], r[0], {"item_name"})
                break


@operator("reserved_item_name", "static")
def op_reserved(s):
    for sd in surveys(s).values():
        for i in items(sd):
            if i.get("type") == "calculate":
                sv, nm = sd["name"], i["name"]
                def f(m, sv=sv, nm=nm):
                    it = next(x for x in items(surveys(m)[sv]) if x.get("name") == nm)
                    it["name"] = "iteration"
                    return f"calculate item {nm} in {sv} renamed to `iteration`"
                r = mutate(s, f)
                yield Mutant("reserved_item_name", "static", r[1], r[0], {"item_name"})


@operator("loop_survey_no_expiry", "static")
def op_loop_expiry(s):
    order = [u["position"] for u in units(s)]
    for u in units(s):
        t, p = u.get("if_true"), u["position"]
        if u.get("type") != "SkipBackward" or not isinstance(t, int) or t > p:
            continue
        body = [find_unit(s, q) for q in order if t <= q <= p]
        if not any(b.get("type") in ("Pause", "Wait") for b in body):
            continue
        for b in body:
            sd = b.get("survey_data") if b.get("type") == "Survey" else None
            st = (sd or {}).get("settings") or {}
            if sd and not self_completing(sd) and float(st.get("expire_invitation_after") or 0) > 0:
                q = b["position"]
                def f(m, q=q):
                    st2 = find_unit(m, q)["survey_data"].setdefault("settings", {})
                    st2["expire_invitation_after"] = 0
                    return f"survey at {q} in the timed loop: expire_invitation_after → 0"
                r = mutate(s, f)
                yield Mutant("loop_survey_no_expiry", "static", r[1], r[0], {"R-SURVEY-3"})


@operator("cron_off", "static")
def op_cron_off(s):
    if any(u.get("type") in ("Pause", "Wait") for u in units(s)):
        def f(m):
            m.setdefault("settings", {})["cron_active"] = 0
            return "run setting cron_active → 0 (run has Pause/Wait units)"
        r = mutate(s, f)
        yield Mutant("cron_off", "static", r[1], r[0], {"R-QUEUE-1"})


@operator("cron_only_email_after_survey", "static")
def op_cron_only(s):
    us = units(s)
    for i, u in enumerate(us):
        if u.get("type") != "Email":
            continue
        j = i - 1
        while j >= 0 and us[j].get("type") in AUTOMATED:
            j -= 1
        if j >= 0 and us[j].get("type") == "Survey":
            p, src = u["position"], us[j]["position"]
            def f(m, p=p, src=src):
                find_unit(m, p)["cron_only"] = 1
                return f"Email at {p} (reached from the survey at {src}) → cron_only = 1"
            r = mutate(s, f)
            yield Mutant("cron_only_email_after_survey", "static", r[1], r[0], {"R-EMAIL-1"})


@operator("minutes_and_time", "static")
def op_minutes_time(s):
    for u in units(s):
        if u.get("type") in ("Pause", "Wait") and float(u.get("wait_minutes") or 0) > 0 and \
                str(u.get("wait_until_time") or "") in ("", "00:00", "00:00:00", "None"):
            p = u["position"]
            def f(m, p=p):
                find_unit(m, p)["wait_until_time"] = "09:00"
                return f"Pause at {p} with wait_minutes gets wait_until_time 09:00 (meant: then at 9 am)"
            r = mutate(s, f)
            yield Mutant("minutes_and_time", "static", r[1], r[0], {"R-PAUSE-1"})


@operator("number_without_range", "static")
def op_number_range(s):
    for sd in surveys(s).values():
        for i in items(sd):
            if i.get("type") == "number" and i.get("type_options"):
                sv, nm = sd["name"], i["name"]
                def f(m, sv=sv, nm=nm):
                    it = next(x for x in items(surveys(m)[sv]) if x.get("name") == nm)
                    old = it.pop("type_options")
                    return f"number item {nm} in {sv}: type_options `{old}` removed"
                r = mutate(s, f)
                yield Mutant("number_without_range", "static", r[1], r[0], {"number_no_range"})


# gap -------------------------------------------------------------------------------
_FLIP = {">=": ">", ">": ">=", "<=": "<", "<": "<="}


@operator("comparison_off_by_one", "gap")
def op_cmp(s):
    for u in units(s):
        cond = str(u.get("condition", "")) if u.get("type") in SKIPS else ""
        m0 = re.search(r"(?<![<>=!])(>=|<=|>|<)(?![=-])", cond)
        if m0:
            p = u["position"]
            def f(m, p=p, m0=m0):
                v = find_unit(m, p)
                old = v["condition"]
                v["condition"] = old[:m0.start()] + _FLIP[m0.group(1)] + old[m0.end():]
                return f"condition at {p}: `{m0.group(1)}` → `{_FLIP[m0.group(1)]}`"
            r = mutate(s, f)
            yield Mutant("comparison_off_by_one", "gap", r[1], r[0])


@operator("negated_comparison", "gap")
def op_negate(s):
    for u in units(s):
        if u.get("type") in SKIPS and "==" in str(u.get("condition", "")):
            p = u["position"]
            def f(m, p=p):
                v = find_unit(m, p)
                v["condition"] = v["condition"].replace("==", "!=", 1)
                return f"condition at {p}: first `==` → `!=`"
            r = mutate(s, f)
            yield Mutant("negated_comparison", "gap", r[1], r[0])


@operator("drop_isTRUE", "gap")
def op_drop_istrue(s):
    for u in units(s):
        cond = str(u.get("condition", "")) if u.get("type") in SKIPS else ""
        m0 = re.match(r"^\s*isTRUE\((.*)\)\s*$", cond, re.S)
        if m0 and analysis._single_call(cond):
            p, inner = u["position"], m0.group(1)
            def f(m, p=p, inner=inner):
                find_unit(m, p)["condition"] = inner
                return f"condition at {p}: isTRUE() wrapper removed (NA now halts or jumps)"
            r = mutate(s, f)
            yield Mutant("drop_isTRUE", "gap", r[1], r[0])


@operator("first_row_instead_of_last", "gap")
def op_first_row(s):
    for idx, (c, k, kind) in enumerate(text_fields(s)):
        if kind != "condition":
            continue
        m0 = re.search(r"tail\((\w+\$\w+),\s*1\)", c[k])
        if m0:
            def f(m, idx=idx, m0=m0):
                c2, k2 = nth_field(m, idx)
                c2[k2] = c2[k2].replace(m0.group(0), m0.group(1), 1)
                return f"condition: `{m0.group(0)}` → `{m0.group(1)}` (first row decides)"
            r = mutate(s, f)
            yield Mutant("first_row_instead_of_last", "gap", r[1], r[0])


@operator("bare_item_typo", "gap")
def op_bare_typo(s):
    for sd in surveys(s).values():
        names = {i.get("name") for i in items(sd)}
        for i in items(sd):
            for k in ("showif", "value"):
                expr = i.get(k)
                if not isinstance(expr, str):
                    continue
                hit = next((n for n in re.findall(r"(?<![\w$.])([A-Za-z]\w+)\b(?!\s*\()", expr)
                            if n in names and n != i.get("name")), None)
                if hit:
                    sv, nm = sd["name"], i["name"]
                    def f(m, sv=sv, nm=nm, k=k, hit=hit):
                        it = next(x for x in items(surveys(m)[sv]) if x.get("name") == nm)
                        bad = typo(hit, names)
                        it[k] = re.sub(rf"(?<![\w$.]){hit}\b", bad, it[k], count=1)
                        return f"{k} of {nm} in {sv}: item `{hit}` → `{bad}` (no such item)"
                    r = mutate(s, f)
                    yield Mutant("bare_item_typo", "gap", r[1], r[0])


@operator("more_shuffle_groups", "gap")
def op_shuffle(s):
    for u in units(s):
        if u.get("type") == "Shuffle":
            p = u["position"]
            def f(m, p=p):
                v = find_unit(m, p)
                old = int(v.get("groups") or 2)
                v["groups"] = old + 1
                return f"Shuffle at {p}: groups {old} → {old + 1} (no branch for the new group)"
            r = mutate(s, f)
            yield Mutant("more_shuffle_groups", "gap", r[1], r[0])


# equivalent ------------------------------------------------------------------------
@operator("shift_positions", "equivalent")
def op_shift(s):
    def f(m):
        for u in m["units"]:
            if isinstance(u.get("position"), int):
                u["position"] += 5
            if u.get("type") in SKIPS and isinstance(u.get("if_true"), int):
                u["if_true"] += 5
            if u.get("type") == "Wait":
                try:
                    u["body"] = int(u["body"]) + 5
                except (KeyError, TypeError, ValueError):
                    pass
        return "every position, if_true and Wait body + 5"
    r = mutate(s, f)
    yield Mutant("shift_positions", "equivalent", r[1], r[0])


@operator("rename_survey_everywhere", "equivalent")
def op_rename(s):
    for sv in surveys(s):
        if len(sv) < 4:
            continue
        def f(m, sv=sv):
            new = sv + "_v2"
            surveys(m)[sv]["name"] = new
            for c, k, _ in list(text_fields(m)):
                c[k] = re.sub(rf"(?<![\w.]){re.escape(sv)}(?=\$|\b)", new, c[k])
            return f"survey {sv} renamed to {new} in every R field"
        r = mutate(s, f)
        yield Mutant("rename_survey_everywhere", "equivalent", r[1], r[0])


@operator("wrap_isTRUE", "equivalent")
def op_wrap(s):
    for u in units(s):
        cond = str(u.get("condition", "")) if u.get("type") in SKIPS else ""
        if cond.strip() and "isTRUE" not in cond and "<-" not in cond and "#" not in cond \
                and "\n" not in cond.strip() \
                and re.search(r"==|!=|>=|<=|<|>|%in%|&|\|", cond):
            p = u["position"]
            def f(m, p=p):
                v = find_unit(m, p)
                v["condition"] = f"isTRUE({v['condition'].strip()})"
                return f"condition at {p} wrapped in isTRUE()"
            r = mutate(s, f)
            yield Mutant("wrap_isTRUE", "equivalent", r[1], r[0])


@operator("respace_operators", "equivalent")
def op_space(s):
    for u in units(s):
        cond = str(u.get("condition", "")) if u.get("type") in SKIPS else ""
        if re.search(r"==|!=|>=|<=", cond):
            p = u["position"]
            def f(m, p=p):
                v = find_unit(m, p)
                c = re.sub(r"\s*(==|!=|>=|<=)\s*", r"\1", v["condition"])
                v["condition"] = "\n  " + c + "\n"
                return f"condition at {p}: spaces around comparisons removed, wrapped in newlines"
            r = mutate(s, f)
            yield Mutant("respace_operators", "equivalent", r[1], r[0])


# ── Running ─────────────────────────────────────────────────────────────────────────
def load_corpus(patterns: list[str]) -> list[tuple[str, dict]]:
    runs, seen = [], set()
    for pat in patterns:
        for path in sorted(glob.glob(pat)):
            try:
                # task runs name their surveys {{prefix}}_… (filled in per trial)
                data = json.loads(Path(path).read_text(encoding="utf-8").replace("{{prefix}}", "ref"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or not isinstance(data.get("units"), list):
                continue
            h = hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            p = Path(path)
            label = f"{p.parent.name}/{p.name}" if p.name in ("run.json", "reference.json") else p.stem
            runs.append((label, data))
    return runs


def evaluate(corpus: list[tuple[str, dict]], write_dir: Path | None) -> dict:
    rng = random.Random(SEED)
    results, errors = [], []
    clean_findings = {}
    for label, run in corpus:
        base = findings(run)
        clean_findings[label] = base
        base_count = Counter(c for c, _, _ in base)
        for name, _, op in OPERATORS:
            try:
                muts = list(op(run))
            except Exception as e:  # odd export shapes: report, don't stop the eval
                errors.append(f"{name} on {label}: {type(e).__name__}: {e}")
                continue
            if len(muts) > PER_OPERATOR:
                muts = rng.sample(muts, PER_OPERATOR)
            for k, mu in enumerate(muts):
                got = findings(mu.structure)
                cnt = Counter(c for c, _, _ in got)
                new = {c for c in cnt if cnt[c] > base_count.get(c, 0)}
                new_msgs = [msg for c, _, msg in got if c in new]
                results.append({"run": label, "op": mu.op, "kind": mu.kind, "what": mu.what,
                                "expect": sorted(mu.expect), "new": sorted(new),
                                "detected": bool(mu.expect & new), "new_messages": new_msgs})
                if write_dir:
                    d = write_dir / f"{label.replace('/', '__')}__{mu.op}__{k}"
                    d.mkdir(parents=True, exist_ok=True)
                    (d / "run.json").write_text(json.dumps(mu.structure, indent=2, ensure_ascii=False))
                    (d / "mutation.json").write_text(json.dumps(
                        {"run": label, "op": mu.op, "kind": mu.kind, "what": mu.what,
                         "expect": sorted(mu.expect), "static_findings": new_msgs}, indent=2))
    return {"results": results, "clean": clean_findings, "errors": errors}


def report(ev: dict, corpus_size: int) -> str:
    res, clean = ev["results"], ev["clean"]
    static = [r for r in res if r["kind"] == "static"]
    gap = [r for r in res if r["kind"] == "gap"]
    eq = [r for r in res if r["kind"] == "equivalent"]
    det = sum(r["detected"] for r in static)
    fa = [r for r in eq if r["new"]]
    out = [
        "# Mutation eval: static checks",
        "",
        f"Corpus: {corpus_size} runs that work on the engine. R syntax check: "
        f"{'on' if analysis._r_available() else 'OFF (R not installed)'}.",
        "",
        f"- **Detection** (static mutants): {det}/{len(static)} "
        f"({100 * det / max(len(static), 1):.0f}%)",
        f"- **False alarms** (equivalent mutants with a new finding): {len(fa)}/{len(eq)}",
        f"- **Gap mutants** (real bugs no static check should see) that something flagged anyway: "
        f"{sum(bool(r['new']) for r in gap)}/{len(gap)}",
        "",
        "## Static mutants by operator",
        "",
        "| Operator | Detected | Expected finding | Missed in |",
        "|---|---|---|---|",
    ]
    by_op = defaultdict(list)
    for r in static:
        by_op[r["op"]].append(r)
    for op, rs in sorted(by_op.items()):
        missed = sorted({r["run"] for r in rs if not r["detected"]})
        out.append(f"| {op} | {sum(r['detected'] for r in rs)}/{len(rs)} | {', '.join(rs[0]['expect'])} | "
                   f"{', '.join(missed) or '-'} |")
    misses = [r for r in static if not r["detected"]]
    if misses:
        out += ["", "### Missed", ""]
        for r in misses:
            extra = f" (other findings: {', '.join(r['new'])})" if r["new"] else ""
            out.append(f"- `{r['op']}` in {r['run']}: {r['what']}{extra}")
    noisy = Counter((r["op"], c) for r in static if r["detected"] for c in set(r["new"]) - set(r["expect"]))
    if noisy:
        out += ["", "### Extra findings on detected mutants", "",
                "Usually follow-on findings (a renamed item breaks the R that uses it).", ""]
        out += [f"- `{op}` also gave `{c}` ({n}×)" for (op, c), n in sorted(noisy.items())]
    out += ["", "## False alarms on equivalent changes", ""]
    if not fa:
        out.append(f"None ({len(eq)} equivalent mutants).")
    for r in fa:
        out.append(f"- `{r['op']}` in {r['run']}: {r['what']}")
        out += [f"  - {m[:200]}" for m in r["new_messages"]]
    out += ["", "## Gap mutants", "", "| Operator | Mutants | Flagged by something |", "|---|---|---|"]
    by_op = defaultdict(list)
    for r in gap:
        by_op[r["op"]].append(r)
    for op, rs in sorted(by_op.items()):
        out.append(f"| {op} | {len(rs)} | {sum(bool(r['new']) for r in rs)} |")
    out += ["", "## Findings on the clean runs", "",
            "These runs work on the engine: an error here is a false positive; check each warning.", ""]
    for label, fs in clean.items():
        if fs:
            out.append(f"- **{label}**")
            out += [f"  - [{sev}] `{cat}`: {msg[:220]}" for cat, sev, msg in fs]
    if ev["errors"]:
        out += ["", "## Operator errors", ""] + [f"- {e}" for e in ev["errors"]]
    unc = [r for r in res if "uncategorized" in r["new"]]
    if unc or any(c == "uncategorized" for fs in clean.values() for c, _, _ in fs):
        out += ["", "**Some findings are uncategorized: update `_CATEGORIES` in evals/mutations.py.**"]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--corpus", action="append", default=[], help="extra glob(s) of run JSON files")
    ap.add_argument("--only-extra", action="store_true", help="skip the default corpus")
    ap.add_argument("--out", type=Path, help="write the markdown report here")
    ap.add_argument("--json", type=Path, help="write raw results here")
    ap.add_argument("--write-mutants", type=Path, help="write each mutant run + mutation.json here")
    args = ap.parse_args()

    corpus = load_corpus(([] if args.only_extra else DEFAULT_CORPUS) + args.corpus)
    if not corpus:
        sys.exit("no runs found")
    ev = evaluate(corpus, args.write_mutants)
    text = report(ev, len(corpus))
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    if args.json:
        args.json.write_text(json.dumps(ev["results"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
