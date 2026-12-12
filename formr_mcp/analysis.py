from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from formr_mcp.utils import load_structure
from formr_mcp.validation import undefined_choice_lists

_R_AVAILABLE: bool | None = None


def _text(value: Any) -> str:
    """A field that holds R code or text; exports may store constants as numbers (value: 1)."""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def _r_available() -> bool:
    global _R_AVAILABLE
    if _R_AVAILABLE is None:
        try:
            result = subprocess.run(
                ["R", "--vanilla", "--slave", "-e", "cat('ok')"],
                capture_output=True, timeout=5,
            )
            _R_AVAILABLE = result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            _R_AVAILABLE = False
    return _R_AVAILABLE


# ── R expression extraction ──────────────────────────────────────────
_DOLLAR_RE = re.compile(r"\b(\w+)\$(\w+R?)\b")
# Local R assignments: `x <- ...`, `x = ...` (but not ==, <=, >=, !=). Used to tell
# locally-built data frames (df, survey_results, past_data, ...) apart from survey references.
_ASSIGN_RE = re.compile(r"\b(\w+)\s*(?:<-|(?<![=!<>])=(?!=))")
_INLINE_R_RE = re.compile(r"`r\s+([^`]+)`")
_R_CHUNK_RE = re.compile(r"```\{r[^}]*}\s*\n(.*?)```", re.DOTALL)


def _extract_r_expressions(structure: dict) -> list[dict]:
    sources: list[dict] = []
    units = structure.get("units", [])

    for unit in units:
        pos = unit.get("position", "?")
        utype = unit.get("type", "?")
        desc = unit.get("description", "")

        if utype in ("Branch", "SkipForward", "SkipBackward"):
            condition = _text(unit.get("condition"))
            if condition.strip():
                sources.append({
                    "expr": condition,
                    "location": f"Branch/Skip condition at position {pos}",
                    "type": "condition",
                })

        if utype in ("Pause", "Wait"):
            relative_to = _text(unit.get("relative_to"))
            if relative_to.strip():
                sources.append({
                    "expr": relative_to,
                    "location": f"Pause/Wait relative_to at position {pos}",
                    "type": "relative_to",
                })

        if utype == "External":
            address = _text(unit.get("address"))
            if address.strip() and not address.startswith("http"):
                sources.append({
                    "expr": address,
                    "location": f"External address at position {pos}",
                    "type": "address",
                })

        if utype in ("Page", "Endpage"):
            body = unit.get("body", "")
            if body:
                for m in _INLINE_R_RE.finditer(body):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"{utype} body at position {pos} (inline R)",
                        "type": "knitr_inline",
                    })
                for m in _R_CHUNK_RE.finditer(body):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"{utype} body at position {pos} (R chunk)",
                        "type": "knitr_chunk",
                    })

        if utype == "Email":
            body = unit.get("body", "")
            if body:
                for m in _INLINE_R_RE.finditer(body):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"Email body at position {pos} (inline R)",
                        "type": "knitr_inline",
                    })
            subject = unit.get("subject", "")
            if subject:
                for m in _INLINE_R_RE.finditer(subject):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"Email subject at position {pos} (inline R)",
                        "type": "knitr_inline",
                    })

        if utype == "Pause":
            body = unit.get("body", "")
            if body:
                for m in _INLINE_R_RE.finditer(body):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"Pause body at position {pos} (inline R)",
                        "type": "knitr_inline",
                    })
                for m in _R_CHUNK_RE.finditer(body):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"Pause body at position {pos} (R chunk)",
                        "type": "knitr_chunk",
                    })

        if utype == "Survey":
            sd = unit.get("survey_data")
            if not isinstance(sd, dict):
                continue
            sname = sd.get("name", "(unnamed)")
            items = sd.get("items", [])
            if not isinstance(items, list):
                continue

            for item in items:
                if not isinstance(item, dict):
                    continue
                iname = item.get("name", "(unnamed)")
                itype = item.get("type", "")

                showif = _text(item.get("showif"))
                if showif.strip():
                    js_prefix = "//js_only"
                    expr = showif
                    stype = "showif"
                    if expr.startswith(js_prefix):
                        expr = expr[len(js_prefix):].strip()
                        stype = "showif (js_only, R portion)"
                    sources.append({
                        "expr": expr,
                        "location": f"Item '{iname}' showif in survey '{sname}' (position {pos})",
                        "type": stype,
                    })

                value = _text(item.get("value"))
                if value.strip() and value.strip() != "sticky":
                    sources.append({
                        "expr": value,
                        "location": f"Item '{iname}' value in survey '{sname}' (position {pos})",
                        "type": "value",
                    })

                label = item.get("label", "") or ""
                for m in _INLINE_R_RE.finditer(label):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"Item '{iname}' label in survey '{sname}' (position {pos})",
                        "type": "knitr_inline",
                    })
                for m in _R_CHUNK_RE.finditer(label):
                    sources.append({
                        "expr": m.group(1),
                        "location": f"Item '{iname}' label in survey '{sname}' (position {pos})",
                        "type": "knitr_chunk",
                    })

    return sources


# ── R syntax validation ───────────────────────────────────────────────

def _validate_r_syntax(expressions: list[str]) -> dict[str, str | None]:
    """Parse each expression with R; None if it parses, else R's first error line.

    One R process for all of them, each expression read from its own file: code passed
    through `R -e` loses a level of backslashes ("\\\\|" arrived as "\\|", a false error)."""
    if not _r_available() or not expressions:
        return {}
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for i, expr in enumerate(expressions):
            f = Path(tmp) / f"e{i}.R"
            f.write_text(expr, encoding="utf-8")
            files.append(f)
        script = Path(tmp) / "check.R"
        script.write_text(
            "for (f in commandArgs(trailingOnly = TRUE)) {\n"
            "  msg <- tryCatch({ parse(file = f, encoding = 'UTF-8'); '' },\n"
            "                  error = function(e) conditionMessage(e))\n"
            "  msg <- gsub('[\\r\\n]+', ' ', sub('^[^:]*e[0-9]+\\\\.R:', '', msg))\n"
            "  cat(basename(f), '\\t', msg, '\\n', sep = '')\n"
            "}\n", encoding="utf-8")
        try:
            result = subprocess.run(["Rscript", "--vanilla", str(script), *map(str, files)],
                                    capture_output=True, text=True, timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return {}
    out: dict[str, str] = {}
    for line in result.stdout.splitlines():
        name, _, msg = line.partition("\t")
        out[name] = msg.strip()
    errors: dict[str, str | None] = {}
    for i, expr in enumerate(expressions):
        msg = out.get(f"e{i}.R")
        if msg is None:
            continue
        errors[expr] = msg or None
    return errors


# ── Variable reference checker ───────────────────────────────────────

def _extract_dollar_refs(expr: str) -> list[tuple[str, str]]:
    # `pkg::obj$x` (knitr::opts_chunk$set) is a package object, not a survey
    return [(m.group(1), m.group(2)) for m in _DOLLAR_RE.finditer(expr)
            if expr[max(0, m.start() - 2):m.start()] != "::"]


_FUNCTION_PARAMS_RE = re.compile(r"\bfunction\s*\(([^)]*)\)")
_FOR_VAR_RE = re.compile(r"\bfor\s*\(\s*(\w+)\s+in\b")


def _r_locals(code: str) -> set[str]:
    """Names R code defines itself: assignments, function parameters, for-loop variables."""
    names = {m.group(1) for m in _ASSIGN_RE.finditer(code)}
    names |= {m.group(1) for m in _FOR_VAR_RE.finditer(code)}
    for m in _FUNCTION_PARAMS_RE.finditer(code):
        for param in m.group(1).split(","):
            name = param.split("=")[0].strip()
            if re.fullmatch(r"[A-Za-z.][\w.]*", name):
                names.add(name)
    return names


def _check_variable_references(structure: dict) -> list[dict]:
    findings: list[dict] = []

    survey_items: dict[str, set[str]] = {}
    units = structure.get("units", [])
    survey_positions: dict[str, int] = {}

    for unit in units:
        if unit.get("type") != "Survey":
            continue
        sd = unit.get("survey_data")
        if not isinstance(sd, dict):
            continue
        sname = sd.get("name", "")
        items = sd.get("items", [])
        pos = unit.get("position", "?")
        if sname:
            survey_positions[sname] = pos
            names = set()
            for item in items:
                if isinstance(item, dict):
                    iname = item.get("name", "")
                    if iname:
                        names.add(iname)
            survey_items[sname] = names

    # A Survey unit without embedded survey_data (a structure fetched without surveys) hides
    # its name: an unknown survey name may be that one, so it is not reported.
    blind = any(u.get("type") == "Survey" and not (isinstance(u.get("survey_data"), dict)
                                                    and u["survey_data"].get("name"))
                for u in units)

    builtin_tables = {
        "survey_unit_sessions", "survey_run_sessions", "survey_users",
        "externals", "shuffle",
        # `.formr` system object (e.g. .formr$run_name); the regex drops the leading dot.
        "formr",
    }

    FORMR_SYSTEM_COLUMNS = {"created", "modified", "ended", "expired"}

    # Functions / globals defined in the run's custom_r store are injected before every R
    # evaluation, so `name$...` where name comes from custom_r is not a survey reference.
    custom_r = structure.get("settings", {}).get("custom_r") or ""
    custom_r_names = {m.group(1) for m in _ASSIGN_RE.finditer(custom_r)}

    expressions = _extract_r_expressions(structure)
    seen_issues: set[tuple[str, str, str]] = set()

    # The R chunks and inline R of one knitted text (a Page body, an Email body) share one
    # environment: `d <- survey` in the setup chunk defines `d` for every later chunk.
    def document(location: str) -> str:
        return re.sub(r" \((?:inline R|R chunk)\)$", "", location)

    doc_locals: dict[str, set[str]] = {}
    for source in expressions:
        doc_locals.setdefault(document(source["location"]), set()).update(_r_locals(source["expr"]))

    for source in expressions:
        # Names the code defines itself are R locals (data frames, intermediates, function
        # parameters), not survey references, e.g. `df <- formr_api_fetch_results(...)` then `df$col`.
        locals_here = doc_locals.get(document(source["location"]), set())
        refs = _extract_dollar_refs(source["expr"])
        for survey_name, var_name in refs:
            if survey_name in builtin_tables:
                continue
            if survey_name in locals_here or survey_name in custom_r_names:
                continue
            if survey_name not in survey_items:
                if blind:
                    continue
                key = (source["location"], survey_name, "missing_survey")
                if key not in seen_issues:
                    seen_issues.add(key)
                    findings.append({
                        "severity": "error",
                        "message": f"Survey '{survey_name}' referenced in {source['location']} but no survey unit with that name exists",
                        "location": source["location"],
                    })
            elif var_name not in survey_items[survey_name] and var_name not in FORMR_SYSTEM_COLUMNS:
                key = (source["location"], survey_name, var_name)
                if key not in seen_issues:
                    seen_issues.add(key)
                    findings.append({
                        "severity": "error",
                        "message": f"Item '{var_name}' referenced from survey '{survey_name}' not found — "
                                    f"{source['location']}",
                        "location": source["location"],
                    })

    return findings


# ── Branch flow validator ────────────────────────────────────────────

def _check_branch_flow(structure: dict) -> list[dict]:
    findings: list[dict] = []
    units = structure.get("units", [])
    positions: dict[int, dict] = {}
    branch_targets: list[tuple[int, int, str]] = []

    for unit in units:
        pos = unit.get("position")
        if not isinstance(pos, int):
            continue
        positions[pos] = unit
        utype = unit.get("type", "")

        if utype in ("Branch", "SkipForward", "SkipBackward"):
            if_true = unit.get("if_true")
            if isinstance(if_true, int):
                branch_targets.append((pos, if_true, utype))

    all_positions = set(positions.keys())

    for pos, target, utype in branch_targets:
        if target not in all_positions:
            findings.append({
                "severity": "error",
                "message": f"{utype} at position {pos} targets if_true={target}, but no unit exists at that position",
                "location": f"{utype} at position {pos}",
            })

    if not positions:
        return findings

    min_pos = min(all_positions)
    first_unit = positions.get(min_pos, {})
    first_type = first_unit.get("type", "")
    if first_type in ("Page", "Endpage"):
        findings.append({
            "severity": "error",
            "message": f"The first unit (position {min_pos}) is a '{first_type}' — "
                        f"runs must start with a content unit like Survey or Privacy, "
                        f"not an endpoint",
            "location": f"Position {min_pos} ({first_type})",
        })

    successors: dict[int, set[int]] = {p: set() for p in all_positions}
    sorted_pos = sorted(all_positions)
    for i, p in enumerate(sorted_pos):
        # Page/Endpage end the run session: no sequential successor.
        if (i + 1 < len(sorted_pos) and positions[p].get("type") not in ("Page", "Endpage")
                and not _always_jumps(positions[p])):
            successors[p].add(sorted_pos[i + 1])

    for pos, target, utype in branch_targets:
        successors[pos].add(target)
    # A computed jump may go anywhere: nothing is unreachable through it.
    for p in all_positions:
        if _maybe_computed_jump(positions[p]):
            successors[p].update(all_positions)
    # A Wait jumps to its body position (run-semantics R-WAIT-1): that target is reachable.
    for p, unit in positions.items():
        if unit.get("type") == "Wait":
            try:
                successors[p].add(int(unit.get("body")))
            except (TypeError, ValueError):
                pass

    reachable = set()
    stack = [min_pos]
    while stack:
        p = stack.pop()
        if p in reachable:
            continue
        reachable.add(p)
        for s in successors.get(p, set()):
            if s not in reachable:
                stack.append(s)

    # Check Wait body values (should be integer positions, not display content)
    for p, unit in positions.items():
        utype = unit.get("type", "")
        if utype == "Wait":
            body = unit.get("body")
            if body is not None:
                try:
                    body_int = int(body)
                    if body_int not in all_positions:
                        findings.append({
                            "severity": "warning",
                            "message": f"Wait body value '{body}' at position {p} is not a valid position "
                                       f"in this run. Valid positions: {sorted(all_positions)}. "
                                       f"Wait body is the position the participant jumps to when they reach or "
                                       f"open the Wait before it elapses, not display content.",
                            "location": f"Wait body at position {p}",
                        })
                except (ValueError, TypeError):
                    findings.append({
                        "severity": "error",
                        "message": f"Wait body should be an integer position number, not '{body}'. "
                                   f"Wait body is the position the participant jumps to when they reach or "
                                   f"open the Wait before it elapses, NOT display content. Use Pause "
                                   f"units for display text.",
                        "location": f"Wait body at position {p}",
                    })

    for p, unit in positions.items():
        utype = unit.get("type", "")
        if p not in reachable:
            desc = unit.get("description", "")
            label = f"'{desc}'" if desc else f"({utype})"
            findings.append({
                "severity": "warning",
                "message": f"Position {p} {label} appears unreachable — no path from the first unit "
                           f"reaches it (Page/Endpage units end the session; only a branch can jump past them). "
                           f"Fine if participants are moved there by hand",
                "location": f"Position {p} ({utype})",
            })

    return findings


# ── Item consistency checker ─────────────────────────────────────────

def _check_item_consistency(structure: dict) -> list[dict]:
    findings: list[dict] = []
    units = structure.get("units", [])

    for unit in units:
        if unit.get("type") != "Survey":
            continue
        sd = unit.get("survey_data")
        if not isinstance(sd, dict):
            continue
        sname = sd.get("name", "(unnamed)")
        pos = unit.get("position", "?")
        items = sd.get("items", [])
        if not isinstance(items, list):
            continue

        item_names = set()

        for item in items:
            if not isinstance(item, dict):
                continue
            iname = item.get("name", "")
            itype = item.get("type", "")
            if iname:
                item_names.add(iname)


            if itype == "calculate":
                value = _text(item.get("value"))
                if not value.strip():
                    findings.append({
                        "severity": "warning",
                        "message": f"Calculate item '{iname}' in survey '{sname}' has empty value — "
                                    f"calculate items need an R expression",
                        "location": f"Survey '{sname}' at position {pos}, item '{iname}'",
                    })

        for cl, users in undefined_choice_lists(items).items():
            findings.append({
                "severity": "error",
                "message": f"Choice list '{cl}' (used by {', '.join(users)}) is not defined in survey "
                            f"'{sname}': no item there has 'choice_list': '{cl}' with 'choices'. "
                            f"formr rejects the whole survey",
                "location": f"Survey '{sname}' at position {pos}",
            })

        settings = sd.get("settings")
        if isinstance(settings, dict):
            use_paging = settings.get("use_paging")
            if use_paging is not None and use_paging != 0:
                findings.append({
                    "severity": "error",
                    "message": f"Survey '{sname}' has use_paging={use_paging}. "
                                f"Custom Paging is legacy and unsupported — "
                                f"use 'submit' items to create page breaks.",
                    "location": f"Survey '{sname}' at position {pos}",
                })
            if "page_items" in settings:
                findings.append({
                    "severity": "error",
                    "message": f"Survey '{sname}' uses 'page_items' in settings. "
                                f"page_items is not supported — "
                                f"use 'submit' items in the item list to create page breaks.",
                    "location": f"Survey '{sname}' at position {pos}",
                })

    return findings


# ── Common mistakes detector ──────────────────────────────────────────

_STRING_OR_COMMENT_RE = re.compile(r"#[^\n]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`[^`]*`")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z.][\w.]*$")


def _suspicious_assignment(condition: str) -> bool:
    """True if a condition uses `=` where `==` was likely meant: a lone `=` outside any call's
    parentheses (inside them it is a named argument, and R's syntax check catches the invalid
    ones), unless it assigns a plain name in a statement that is not the last one
    (`val = last(x$y)` on its own line, used below)."""
    code = _STRING_OR_COMMENT_RE.sub(lambda m: " " * len(m.group(0)), condition)
    statements: list[tuple[int, int]] = []
    depth, start = 0, 0
    for i, ch in enumerate(code):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif depth == 0 and ch in "\n;{}":
            statements.append((start, i))
            start = i + 1
    statements.append((start, len(code)))
    statements = [(a, b) for a, b in statements if code[a:b].strip()]
    for n, (a, b) in enumerate(statements):
        depth = 0
        for i in range(a, b):
            ch = code[i]
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth = max(depth - 1, 0)
            elif ch == "=" and depth == 0 and code[i - 1:i] not in ("=", "!", "<", ">") \
                    and code[i + 1:i + 2] != "=":
                lhs = code[a:i].strip()
                if _IDENTIFIER_RE.match(lhs) and n < len(statements) - 1:
                    break  # a local variable, used by a later statement
                return True
    return False


# formr fills these only in Email, External and Page/Endpage units (do_run_shortcodes,
# KnitPlaceholders); probed on v1.16.1: a Pause body and a survey label show them as written.
_PLACEHOLDER_RE = re.compile(r"(?:\\?\{){2}(login_link|login_url|login_code|settings_link|settings_url|"
                             r"logout_link|logout_url)(?:\\?\}){2}")
_PLACEHOLDER_UNITS = ("Email", "External", "Page", "Endpage")
_PLACEHOLDER_R = {"login_link": "`r .formr$login_link`", "login_url": "`r .formr$login_link`",
                  "login_code": "`r .formr$login_code`"}


def _placeholder_warning(name: str, where: str) -> dict:
    fix = _PLACEHOLDER_R.get(name)
    hint = (f"; use R there, e.g. {fix}" + (" (a URL; as a link: [your link](`r .formr$login_link`))"
                                             if name != "login_code" else "")) if fix else \
        "; it has no R equivalent, so put it in an Email or a Page instead"
    return {"severity": "warning",
            "message": f"{{{{{name}}}}} in {where} is shown to participants as written: formr fills "
                       f"placeholders only in Email, External and Page/Endpage units{hint}.",
            "location": where}


def _check_placeholders(units: list[dict]) -> list[dict]:
    findings = []
    for unit in units:
        utype, pos = unit.get("type", ""), unit.get("position", "?")
        if utype == "External":
            address = _text(unit.get("address"))
            # R code (not a plain URL): formr fills only the address R returns; inside the
            # code a placeholder is an opaque token (KnitPlaceholders, probed v1.16.1).
            if re.search(r"\b(?:httr|curl|RCurl|GET|POST|PUT|request|download\.file|url)\s*(?:::|\()", address):
                for m in dict.fromkeys(_PLACEHOLDER_RE.findall(address)):
                    findings.append({
                        "severity": "warning",
                        "message": f"{{{{{m}}}}} in the R code of the External at position {pos}: formr fills "
                                   f"placeholders only in the address R returns; what R does with it (an SMS "
                                   f"text, a URL it calls) gets an opaque token. Use .formr$login_link in R.",
                        "location": f"External at position {pos}"})
            continue
        if utype in _PLACEHOLDER_UNITS:
            continue
        if utype == "Pause":
            for m in dict.fromkeys(_PLACEHOLDER_RE.findall(_text(unit.get("body")))):
                findings.append(_placeholder_warning(m, f"the Pause at position {pos}"))
        sd = unit.get("survey_data") if utype == "Survey" else None
        for item in (sd or {}).get("items", []) if isinstance(sd, dict) else []:
            text = " ".join(_text(item.get(k)) for k in ("label", "label_parsed"))
            choices = item.get("choices")
            if isinstance(choices, dict):
                text += " " + " ".join(_text(v) for v in choices.values())
            for m in dict.fromkeys(_PLACEHOLDER_RE.findall(text)):
                findings.append(_placeholder_warning(
                    m, f"item '{item.get('name', '?')}' of survey '{sd.get('name', '?')}' (position {pos})"))
    return findings


# An item's value is R: an unquoted time or date is arithmetic (08:00 is the sequence 8:0,
# shown as "8"; probed on v1.16.1), not the text the author meant.
_BARE_TIME_OR_DATE_RE = re.compile(r"^\s*(?:\d{1,2}:\d{2}(?::\d{2})?|\d{4}-\d{2}-\d{2})\s*$")


def _check_item_values(units: list[dict]) -> list[dict]:
    findings = []
    for unit in units:
        sd = unit.get("survey_data") if unit.get("type") == "Survey" else None
        for item in (sd or {}).get("items", []) if isinstance(sd, dict) else []:
            value = _text(item.get("value"))
            if _BARE_TIME_OR_DATE_RE.match(value):
                findings.append({
                    "severity": "warning",
                    "message": f"Item '{item.get('name')}' in survey '{sd.get('name')}' has the value "
                               f"{value.strip()}, which formr evaluates as R (a time like 08:00 becomes 8, a "
                               f"date is a subtraction). Write it as an R string: \"\\\"{value.strip()}\\\"\".",
                    "location": f"Item '{item.get('name')}' value",
                })
    return findings


def _check_common_mistakes(structure: dict) -> list[dict]:
    findings: list[dict] = []
    units = structure.get("units", [])
    findings.extend(_check_placeholders(units))
    findings.extend(_check_item_values(units))

    for unit in units:
        pos = unit.get("position", "?")
        utype = unit.get("type", "")

        if utype in ("Branch", "SkipForward", "SkipBackward"):
            condition = _text(unit.get("condition"))
            if condition.strip() and _suspicious_assignment(condition):
                findings.append({
                    "severity": "warning",
                    "message": f"{utype} at position {pos}: condition may contain "
                                f"assignment (=) instead of comparison (==): "
                                f"'{condition}'",
                    "location": f"{utype} condition at position {pos}",
                })

    run_settings = structure.get("settings", {})
    md = run_settings.get("use_material_design")
    if md is not None and md != 0:
        findings.append({
            "severity": "error",
            "message": f"Run-level 'use_material_design' is set to {md}. "
                        f"Material Design is a legacy theme that is not supported.",
            "location": "Run settings",
        })

    expressions = _extract_r_expressions(structure)
    for source in expressions:
        expr = source["expr"].strip()
        if not expr:
            findings.append({
                "severity": "warning",
                "message": f"Empty or whitespace-only R expression in {source['location']}",
                "location": source["location"],
            })

    return findings


# ── Item quality checker ─────────────────────────────────────────────

def _check_item_quality(structure: dict) -> list[dict]:
    """Item-level quality issues that don't break the run but allow bad data —
    e.g. number fields with no min/max so participants can enter out-of-range
    values (the formr server does not impose a default range)."""
    findings: list[dict] = []
    for unit in structure.get("units", []):
        if not isinstance(unit, dict) or unit.get("type") != "Survey":
            continue
        sd = unit.get("survey_data")
        if not isinstance(sd, dict):
            continue
        sname = sd.get("name", "(unnamed)")
        pos = unit.get("position", "?")
        for item in sd.get("items", []):
            if not isinstance(item, dict) or item.get("type") != "number":
                continue
            opts = item.get("type_options")
            has_range = False
            if isinstance(opts, dict):
                has_range = opts.get("min") is not None or opts.get("max") is not None
            elif isinstance(opts, str):
                has_range = bool(re.search(r"\d", opts))
            if not has_range:
                findings.append({
                    "severity": "warning",
                    "message": f"Number item '{item.get('name')}' in survey '{sname}' has no "
                               f"min/max in type_options — participants can enter negative or "
                               f"out-of-range values. Set type_options like '0,120'.",
                    "location": f"Survey '{sname}' at position {pos}, item '{item.get('name')}'",
                })
    return findings


# ── Run-semantics checks ─────────────────────────────────────────────
# Each check states engine behaviour that was tested on formr v1.15.0 and cites the rule in
# the run-semantics spec (skills/formr/references/run-semantics.md, from the website repo's
# formr/spec/). Warnings say what WILL happen; whether that is intended is the author's call.

_AUTOMATED = {"SkipForward", "SkipBackward", "Branch", "Email", "PushMessage", "Shuffle"}
_SKIPS = {"SkipForward", "SkipBackward", "Branch"}
_ENDS = {"Page", "Endpage"}
_MAX_UNITS_PER_REQUEST = 11
# Calls that return a count or a number, not TRUE/FALSE.
_NUMERIC_CALL_RE = re.compile(
    r"^\s*(nrow|ncol|length|sum|max|min|mean|median|round|floor|ceiling|as\.numeric|as\.integer|which)\s*\(")
_BARE_COLUMN_RE = re.compile(r"^\s*(\w+)\$(\w+)\s*$")
_NUMBER_RE = re.compile(r"^\s*-?\d+(\.\d+)?\s*$")


def _single_call(expr: str) -> bool:
    """True if `expr` is one call whose first '(' closes at the very end."""
    expr = expr.strip()
    start = expr.find("(")
    if start < 0 or not expr.endswith(")"):
        return False
    depth = 0
    for i, ch in enumerate(expr[start:], start):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(expr) - 1
    return False


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


# Item types that need no participant input (formr: Item::$no_user_input_required). A survey
# made only of these (and submit buttons) completes itself in whatever request reaches it, so it
# never waits for the participant. `get` is left out: formr may render it.
_NO_INPUT_ITEMS = {"calculate", "server", "referrer", "ip", "random"}


def _self_completing(survey_data: dict) -> bool:
    types = [i.get("type") for i in survey_data.get("items") or [] if isinstance(i, dict)]
    return any(t in _NO_INPUT_ITEMS for t in types) and all(t in _NO_INPUT_ITEMS | {"submit"} for t in types)


_LOGICAL_RE = re.compile(r"==|!=|<=|>=|(?<!<)[<>](?!-)|%in%|&&|\|\||[&|!]|\b(?:isTRUE|isFALSE|identical|"
                         r"is\.na|any|all|exists|grepl|startsWith|endsWith|nzchar)\(|\b(?:TRUE|FALSE)\b")


def _maybe_computed_jump(unit: dict) -> bool:
    """A skip whose condition may return a number jumps to that position (R-SKIP-5), e.g.
    `route(...)` from custom_r: its target is unknown to a static check."""
    if unit.get("type") not in ("SkipForward", "SkipBackward", "Branch"):
        return False
    return not _LOGICAL_RE.search(_text(unit.get("condition")))


def _always_jumps(unit: dict) -> bool:
    """A skip whose condition is the constant TRUE never continues at the next position
    (R-SKIP-1: TRUE jumps; under cron with automatically_jump = 0 it halts instead)."""
    if unit.get("type") not in ("SkipForward", "SkipBackward", "Branch"):
        return False
    cond = re.sub(r"\s+", "", _text(unit.get("condition")))
    return cond in ("TRUE", "T", "isTRUE(TRUE)", "(TRUE)")


def _check_run_semantics(structure: dict) -> list[dict]:
    findings: list[dict] = []
    units = [u for u in structure.get("units", []) if isinstance(u, dict) and isinstance(u.get("position"), int)]
    if not units:
        return findings
    units.sort(key=lambda u: u["position"])
    by_pos = {u["position"]: u for u in units}
    order = [u["position"] for u in units]

    def warn(rule: str, message: str, location: str, severity: str = "warning") -> None:
        findings.append({"severity": severity, "message": f"{message} (run-semantics {rule})", "location": location})

    # Control-flow predecessors: the previous position (unless it is a Stop Point), and every
    # skip whose if_true / Wait whose body points here.
    preds: dict[int, set[int]] = {p: set() for p in order}
    for i, p in enumerate(order):
        if i > 0 and by_pos[order[i - 1]].get("type") not in _ENDS and not _always_jumps(by_pos[order[i - 1]]):
            preds[p].add(order[i - 1])
        u = by_pos[p]
        target = u.get("if_true") if u.get("type") in _SKIPS else u.get("body") if u.get("type") == "Wait" else None
        try:
            target = int(target) if target is not None else None
        except (TypeError, ValueError):
            target = None
        if target in preds:
            preds[target].add(p)

    def surveys_reaching(p: int) -> list[int]:
        """Surveys from which the participant's own request reaches p through automated units only."""
        seen, stack, found = set(), list(preds[p]), set()
        while stack:
            q = stack.pop()
            if q in seen:
                continue
            seen.add(q)
            t = by_pos[q].get("type")
            if t == "Survey":
                found.add(q)
            elif t in _AUTOMATED:
                stack.extend(preds[q])
        return sorted(found)

    def survey_reaches(p: int) -> int | None:
        found = surveys_reaching(p)
        return found[0] if found else None

    # D1: a run must end in a Stop Point, or participants who move past the last unit are
    # ended silently (no final page).
    last = units[-1]
    if last.get("type") not in _ENDS:
        warn("R-MOVE-2", f"The last unit (position {last['position']}, {last.get('type')}) is not a Stop Point: "
             f"a participant who moves past it is ended without a final page", f"Position {last['position']}")

    # D4: more than 11 automated units in a row: one request stops after 11, and the rest
    # wait for the participant's next visit.
    run_start = None
    for i, p in enumerate(order + [None]):
        auto = p is not None and by_pos[p].get("type") in _AUTOMATED
        if auto and run_start is None:
            run_start = i
        elif not auto and run_start is not None:
            n = i - run_start
            if n > _MAX_UNITS_PER_REQUEST:
                warn("R-EXEC-3", f"{n} automated units in a row (positions {order[run_start]}-{order[i - 1]}): "
                     f"formr executes at most {_MAX_UNITS_PER_REQUEST} units per request, so participants stop "
                     f"after position {order[run_start + _MAX_UNITS_PER_REQUEST - 1]} until their next visit",
                     f"Positions {order[run_start]}-{order[i - 1]}")
            run_start = None

    for u in units:
        p, t = u["position"], u.get("type", "")
        loc = f"{t} at position {p}"

        if t in _SKIPS:
            cond = _text(u.get("condition")).strip()
            # D8: a numeric condition is a computed jump target.
            if _NUMBER_RE.match(cond) and round(float(cond)) >= 2:
                warn("R-SKIP-5", f"{t} at position {p}: the condition is the number {cond}, which formr "
                     f"treats as a jump to position {round(float(cond))}, ignoring if_true", loc)
            elif _NUMERIC_CALL_RE.match(cond) and _single_call(cond):
                warn("R-SKIP-5", f"{t} at position {p}: the condition `{cond}` returns a number, not TRUE/FALSE. "
                     f"formr jumps to the position equal to that number (if 2 or more), ignoring if_true. "
                     f"Write a comparison, e.g. `{cond} < 3`", loc)
            elif _BARE_COLUMN_RE.match(cond):
                warn("R-SKIP-4", f"{t} at position {p}: the condition `{cond}` is a bare value. A number of 2 or "
                     f"more is a jump to that position, a string is TRUE unless empty or \"0\", and NA halts. "
                     f"Write a comparison, e.g. `isTRUE({cond} == 1)`", loc)
            # D12: delayed skips are deprecated and wait for a visit after queue cascades.
            for flag in ("automatically_jump", "automatically_go_on"):
                if flag in u and u.get(flag) in (0, "0", False):
                    warn("R-SKIP-7", f"{t} at position {p} has {flag} = 0: when the background queue reaches it "
                         f"(after a Pause), it does not route until the participant visits again. "
                         f"This mode is deprecated; set it to 1", loc)

            # D3: a loop with no unit that waits runs all passes in one request.
            target = u.get("if_true")
            if t == "SkipBackward" and isinstance(target, int) and target <= p:
                body = [by_pos[q] for q in order if target <= q <= p]
                if body and all(b.get("type") in _AUTOMATED for b in body):
                    warn("R-EXEC-3", f"The loop from position {target} to {p} contains no unit that waits "
                         f"(Survey, Pause, Wait, External): every pass runs in the same request, and the request "
                         f"stops after {_MAX_UNITS_PER_REQUEST} units", loc)
                # D5/D6: surveys in a timed loop need an access window.
                if any(b.get("type") in ("Pause", "Wait") for b in body):
                    for b in body:
                        sd = b.get("survey_data") if b.get("type") == "Survey" else None
                        st = sd.get("settings") if isinstance(sd, dict) else None
                        if not isinstance(st, dict) or _self_completing(sd):
                            continue
                        x, y, z = (_num(st.get(k)) for k in
                                   ("expire_invitation_after", "expire_invitation_grace", "expire_after"))
                        sname = sd.get("name", "?")
                        if x == 0:
                            warn("R-SURVEY-3", f"Survey '{sname}' at position {b['position']} is inside the timed "
                                 f"loop {target}-{p} but has no start window (expire_invitation_after = 0): "
                                 f"a participant who ignores one invitation stays at this survey and receives no "
                                 f"further invitations. Fine if every entry must be completed before the next; "
                                 f"otherwise set expire_invitation_after so a missed entry expires", f"Survey '{sname}' at position {b['position']}")
                        elif y == 0 and z == 0:
                            warn("R-SURVEY-3", f"Survey '{sname}' at position {b['position']} in the timed loop "
                                 f"{target}-{p} has a start window but neither a grace period nor an inactivity "
                                 f"limit: once the entry counts as started it never expires, so a participant "
                                 f"who starts it and leaves stays at this survey and gets no further prompts. "
                                 f"Started means a save more than 2 s after the entry was created: a submitted "
                                 f"page, or merely opening it if it has calculate/random items. Set "
                                 f"expire_after (inactivity) or expire_invitation_grace",
                                 f"Survey '{sname}' at position {b['position']}")

        if t == "Wait":
            # D11: the participant's own request that completes a survey reaches the Wait
            # (directly or through skips, emails, pushes) before it elapses, so it jumps to body at once.
            srcs = surveys_reaching(p)
            if srcs:
                prev = order[order.index(p) - 1]
                if srcs == [prev]:
                    how = f"directly follows the Survey at position {prev}"
                else:
                    how = (f"is reached through automated units from the Survey"
                           f"{'s' if len(srcs) > 1 else ''} at position{'s' if len(srcs) > 1 else ''} "
                           f"{', '.join(map(str, srcs))}")
                warn("R-WAIT-1", f"Wait at position {p} {how}: the participant who "
                     f"completes {'that survey' if len(srcs) == 1 else 'any of them'} reaches the Wait in the same request, before it elapses, and jumps "
                     f"to its body position {u.get('body')} at once instead of waiting. To hold participants, put "
                     f"a Pause before the Wait so the background queue reaches it", loc)

        if t in ("Pause", "Wait"):
            # D14: minutes win over a time of day.
            if _num(u.get("wait_minutes")) and _text(u.get("wait_until_time")).strip() not in ("", "00:00", "00:00:00"):
                warn("R-PAUSE-1", f"{t} at position {p} sets both wait_minutes and wait_until_time: the time of "
                     f"day is ignored and the {t} ends {u.get('wait_minutes')} min after arrival", loc)

        if t == "Email" and str(u.get("cron_only", 0)) not in ("0", "", "None", "False"):
            # D16: reached by the participant's own request, a cron_only email is skipped for good.
            src = survey_reaches(p)
            if src is not None:
                warn("R-EMAIL-1", f"Email at position {p} has cron_only and is reached from the Survey at position "
                     f"{src} in the participant's own request: it is skipped there (never sent, not deferred)", loc)

    # D13: deadlines are acted on by the background queue only with cron enabled.
    settings = structure.get("settings") or {}
    if isinstance(settings, dict) and str(settings.get("cron_active", "")) in ("0", "False"):
        timed = [u["position"] for u in units if u.get("type") in ("Pause", "Wait")]
        if timed:
            warn("R-QUEUE-1", f"cron is disabled for this run, but it has Pause/Wait units at {timed}: they end "
                 f"only when the participant opens the link again", "Run settings")

    # A custom_r function given a whole survey reads columns the unit's code never names,
    # and formr provides only the columns named in the unit's own code.
    if isinstance(settings, dict):
        findings.extend(_check_custom_r_survey_args(units, _text(settings.get("custom_r")), warn))

    return findings


_FUNCTION_DEF_RE = re.compile(r"\b([A-Za-z.][\w.]*)\s*(?:<-|=)\s*function\s*\(")
_BRACKET_COLUMN_RE = re.compile(r"\[\[\s*[\"'](\w+)[\"']\s*\]\]")


def _matching(text: str, start: int, open_ch: str, close_ch: str) -> int:
    """Index of the bracket closing the one at text[start], or len(text)."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == open_ch:
            depth += 1
        elif text[i] == close_ch:
            depth -= 1
            if depth == 0:
                return i
    return len(text)


def _split_args(text: str) -> list[str]:
    args, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        args.append(cur.strip())
    return args


def _custom_r_functions(custom_r: str) -> dict[str, list[tuple[str, set[str]]]]:
    """custom_r function name → [(parameter, columns the body reads from it via $ or [[ ]])]."""
    code = _STRING_OR_COMMENT_RE.sub(lambda m: m.group(0) if m.group(0)[0] in "\"'" else " ", custom_r)
    functions: dict[str, list[tuple[str, set[str]]]] = {}
    for m in _FUNCTION_DEF_RE.finditer(code):
        open_paren = m.end() - 1
        close_paren = _matching(code, open_paren, "(", ")")
        params = [a.split("=")[0].strip() for a in _split_args(code[open_paren + 1:close_paren])]
        rest = code[close_paren + 1:]
        stripped = rest.lstrip()
        if stripped.startswith("{"):
            start = len(rest) - len(stripped)
            body = rest[start:_matching(rest, start, "{", "}") + 1]
        else:
            body = rest.split("\n", 1)[0]
        cols = []
        for p in params:
            found = {c for name, c in _DOLLAR_RE.findall(body) if name == p}
            found |= set(re.findall(rf"\b{re.escape(p)}\s*{_BRACKET_COLUMN_RE.pattern}", body))
            cols.append((p, found))
        functions[m.group(1)] = cols
    return functions


def _scale_stem(name: str) -> str:
    """formr's scale stem of an item name (getRunDataNeeded): stress_3R → stress, unless shorter than 3."""
    base = re.sub(r"_?[0-9]{1,3}R?$", "", name, flags=re.IGNORECASE)
    return base if len(base) >= 3 else name


def _check_custom_r_survey_args(units: list[dict], custom_r: str, warn) -> list[dict]:
    if not custom_r.strip():
        return []
    functions = {f: ps for f, ps in _custom_r_functions(custom_r).items() if any(c for _, c in ps)}
    surveys = {u["survey_data"]["name"]: {i.get("name") for i in u["survey_data"].get("items", [])
                                         if isinstance(i, dict)}
               for u in units if u.get("type") == "Survey" and isinstance(u.get("survey_data"), dict)
               and u["survey_data"].get("name")}
    if not functions or not surveys:
        return []
    found: list[dict] = []

    def collect(rule: str, message: str, location: str, severity: str = "warning") -> None:
        found.append({"severity": severity, "message": f"{message} (run-semantics {rule})", "location": location})

    for u in units:
        code = "\n".join(_text(u.get(k)) for k in ("condition", "relative_to", "body", "subject", "address")
                         if u.get("type") != "Wait" or k != "body")
        if not code.strip():
            continue
        words = set(re.findall(r"\w+", code))
        reported = set()
        for fname, params in functions.items():
            for m in re.finditer(rf"(?<![\w.$]){re.escape(fname)}\s*\(", code):
                args = _split_args(code[m.end():_matching(code, m.end() - 1, "(", ")")])
                for i, arg in enumerate(args):
                    if "=" in arg and not arg.startswith("=") and "==" not in arg:
                        pname, arg = (s.strip() for s in arg.split("=", 1))
                        cols = next((c for p, c in params if p == pname), set())
                    else:
                        cols = params[i][1] if i < len(params) else set()
                    if arg not in surveys:
                        continue
                    # formr also provides an item when its scale stem (stress for stress_1) is named.
                    missing = sorted(c for c in cols if c in surveys[arg] and c not in words
                                     and _scale_stem(c) not in words)
                    if missing and (fname, arg) not in reported:
                        reported.add((fname, arg))
                        shown = ", ".join(missing[:4]) + (", …" if len(missing) > 4 else "")
                        collect("R-DATA-1", f"{u.get('type')} at position {u['position']} passes the whole survey "
                                f"'{arg}' to the custom_r function {fname}(), which reads {shown}: formr provides "
                                f"only the columns named in this unit's own code, so those columns are missing. "
                                f"Name them here, e.g. pass {arg}$<item> values as arguments",
                                f"{u.get('type')} at position {u['position']}")
    return found


# ── Main analysis function ───────────────────────────────────────────

def analyze_structure(structure: dict) -> list[dict]:
    """All static findings for a run structure: dicts with severity and message (the R
    syntax check runs only if R is installed)."""
    findings = (_check_variable_references(structure) + _check_branch_flow(structure)
                + _check_item_consistency(structure) + _check_common_mistakes(structure)
                + _check_item_quality(structure) + _check_run_semantics(structure))

    expressions = _extract_r_expressions(structure)
    if expressions and _r_available():
        unique = list(dict.fromkeys(e["expr"] for e in expressions))
        where: dict[str, str] = {}
        for e in expressions:
            where.setdefault(e["expr"], e["location"])
        for expr, err in _validate_r_syntax(unique).items():
            if err is not None:
                short = expr[:80] + ("..." if len(expr) > 80 else "")
                findings.append({"severity": "error",
                                 "message": f"R syntax error in {where.get(expr, '?')}: \"{short}\" → {err}"})
    return findings


def analyze_run(name: str) -> str:
    """Fast static checks. Reports only problems; the real engine is the ground truth
    for behaviour (use test sessions / scenarios for that)."""
    structure = load_structure(name)
    run_name = structure.get("name", name)

    findings = analyze_structure(structure)
    expressions = _extract_r_expressions(structure)
    r_note = ""
    if expressions and not _r_available():
        r_note = f" (R not installed: {len(expressions)} R expressions not syntax-checked)"

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    if not errors and not warnings:
        return f"✅ Run '{run_name}': no issues found{r_note}."

    lines = [f"Run '{run_name}': {len(errors)} error(s), {len(warnings)} warning(s){r_note}"]
    lines += [f"  ❌ {f['message']}" for f in errors]
    lines += [f"  ⚠ {f['message']}" for f in warnings]
    return "\n".join(lines)
