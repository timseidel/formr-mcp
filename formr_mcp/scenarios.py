"""Scenario tests: walk a fresh TEST session through the real formr engine.

A scenario lives in formr/<run>/scenarios/<name>.json::

    {
      "description": "under-18 is screened out",
      "steps": [
        {"answer": {"age": 16, "consent": 1}},
        {"expect": {"position": 50, "text": "Not eligible"}}
      ]
    }

Steps (one key each, run in order):
  answer:   {item: value, ...}  submit the current survey page like a participant
                                (lists for multi-select). Unlisted fields stay empty.
  visit:    true                open the participant page (this runs the engine,
                                like a participant reloading)
  move_to:  <position>          force the session to a position, then visit
  execute:  true                run the engine via the API without a page view
  advance:  true                end the current unit and move on (like the admin button)
  skip_wait: true               advance past Pause/Wait units (time-based) until something else
  wait:     <seconds>           pause the scenario (max 300), e.g. to stay under formr's
                                per-recipient email rate limit between "days"
  expect:   {position, unit_type, ended, text, no_text}
                                check the session; `text` must appear on the page and
                                `no_text` must not (visible text: items hidden by showif
                                and test sessions' hidden debug output don't count)
  expect_email: {to, subject, body, within}
                                wait (default 180 s) for an email to `to` that arrived
                                since the scenario started, with `subject` in its subject
                                and `body` in its text. Reads an AgentMail inbox
                                (AGENTMAIL_API_KEY); `to` must be that inbox's address.

Every run starts with a new test session, so scenarios never touch real data. Test
sessions are marked `testing` in formr and are excluded from pull_results' default.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import re
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from formr_mcp.client import FormrClient
from formr_mcp.utils import run_dir


def run_url(base_url: str, run: str) -> str:
    """Participant URL of a run. FORMR_RUN_URL may be a template with {run}
    (e.g. https://{run}.formr.org/); default: <base_url>/<run>/."""
    tpl = os.getenv("FORMR_RUN_URL", "")
    if tpl:
        return tpl.replace("{run}", run)
    return base_url.rstrip("/") + f"/{run}/"


async def participant_url(client: FormrClient, run: str) -> str:
    """The run's own link from the API (right for every server layout), else run_url()."""
    try:
        link = (await client.get_run(run)).get("link")
    except Exception:
        link = None
    return link or run_url(client.base_url, run)


class _SurveyForm(HTMLParser):
    """Collects the main survey form: action, hidden fields, field names, submit."""

    def __init__(self) -> None:
        super().__init__()
        self.action: str | None = None
        self.hidden: list[tuple[str, str]] = []
        self.fields: set[str] = set()
        # sent as "" when empty, like a browser. Not fields inside a showif block: a browser
        # disables them while hidden, and formr re-checks showif on the server, so leaving
        # them out is right when hidden and still refused when shown and required.
        self.text_fields: set[str] = set()
        self.submit: tuple[str, str] | None = None
        self._in = False
        self._depth = 0
        self._divs: list[bool] = []  # open divs: has data-showif?

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            self._divs.append("data-showif" in a)
        if tag == "form":
            if "main_formr_survey" in (a.get("class") or "") and self.action is None:
                self._in, self._depth, self.action = True, 1, a.get("action")
            elif self._in:
                self._depth += 1
            return
        if not self._in:
            return
        name = a.get("name")
        if not name:
            return
        # A browser never sends a disabled input. formr disables the hidden placeholder of
        # an item its showif hides (Item.php); posting it empty makes formr refuse the page.
        if "disabled" in a:
            return
        typ = (a.get("type") or "").lower()
        if tag == "input" and typ == "hidden":
            if not name.startswith("_item_views"):
                self.hidden.append((name, a.get("value") or ""))
        elif typ == "submit" or tag == "button" and typ in ("", "submit"):
            self.submit = self.submit or (name, a.get("value") or "")
        else:
            self.fields.add(name.removesuffix("[]"))
            if tag in ("textarea", "select") or typ not in ("radio", "checkbox"):
                if not name.endswith("[]") and not any(self._divs):
                    self.text_fields.add(name)

    def handle_endtag(self, tag):
        if tag == "div" and self._divs:
            self._divs.pop()
        if tag == "form" and self._in:
            self._depth -= 1
            if self._depth == 0:
                self._in = False


class _ItemErrors(HTMLParser):
    """Items formr refused on a re-shown page: their wrapper div has class has-error, the
    message is the title of a label-danger span in it (Item.php render())."""

    def __init__(self) -> None:
        super().__init__()
        self._divs: list[dict | None] = []
        self.errors: list[tuple[str, str]] = []  # (item name, message)

    def _current(self) -> dict | None:
        return next((d for d in reversed(self._divs) if d is not None), None)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        if tag == "div":
            self._divs.append({"name": "", "msg": "", "badge": False} if "has-error" in classes else None)
            return
        cur = self._current()
        if cur is None:
            return
        if tag == "span" and "label-danger" in classes and a.get("title"):
            cur["msg"] = cur["msg"] or a["title"]
        if tag == "span" and "badge" in classes:
            cur["badge"] = True
        if tag in ("input", "select", "textarea") and a.get("name") and not cur["name"]:
            n = a["name"]
            if not n.startswith("_item_views"):
                cur["name"] = n.removesuffix("[]")

    def handle_data(self, data):
        cur = self._current()
        if cur is not None and cur["badge"] and data.strip():
            cur["name"], cur["badge"] = data.strip(), False  # test sessions show the item name

    def handle_endtag(self, tag):
        if tag == "div" and self._divs:
            d = self._divs.pop()
            if d is not None:
                self.errors.append((d["name"] or "?", d["msg"] or "refused"))


def _refusal(page: str) -> str:
    """Why formr showed a survey page again: page alerts and refused items."""
    parser = _ItemErrors()
    parser.feed(page)
    items = "; ".join(f"{n}: {m}" for n, m in dict.fromkeys(parser.errors))
    return " | ".join(x for x in (_errors(page), items) if x)


_DIV_TAG_RE = re.compile(r"(?is)<(/?)div\b([^>]*)>")
_CLASS_RE = re.compile(r"""(?is)\bclass=["']([^"']*)["']""")


def _invisible(attrs: str) -> bool:
    """A div a participant doesn't see: what formr adds to test sessions' pages (the test
    bar with every unit's description and its dialogs, templates/admin/run/monkey_bar.php;
    hidden OpenCPU debugger alerts with the units' R/Rmd source,
    print_hidden_opencpu_debug_message) and items hidden by their showif."""
    m = _CLASS_RE.search(attrs)
    classes = set(m.group(1).split()) if m else set()
    return bool(classes & _TEST_SESSION_CLASSES) or ("hidden" in classes and "data-showif" in attrs)


_TEST_SESSION_CLASSES = {"hidden_debug_message", "monkey_bar", "monkey-bar-modal"}
_QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"'})


def _norm(text: str) -> str:
    """For text checks: case and typographic quotes ignored (Markdown renders We're as We’re)."""
    return text.translate(_QUOTES).lower()


def _visible_html(html: str) -> str:
    """The page without divs a participant doesn't see (_invisible)."""
    out, pos, skip_depth, depth = [], 0, 0, 0
    for tag in _DIV_TAG_RE.finditer(html):
        closing = bool(tag.group(1))
        if skip_depth:
            depth += -1 if closing else 1
            if depth == 0:
                pos, skip_depth = tag.end(), 0
            continue
        if not closing and _invisible(tag.group(2)):
            out.append(html[pos:tag.start()])
            skip_depth, depth = 1, 1
    if not skip_depth:
        out.append(html[pos:])
    return "".join(out)


def _page_text(html: str) -> str:
    html = _visible_html(html)
    html = re.sub(r"(?is)<(script|style|iframe)[^>]*>.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def _errors(html: str) -> str:
    # formr's Site::alert writes class='alert alert-danger' (single quotes)
    alerts = re.findall(r"""(?is)<div[^>]*class=["'][^"']*alert-danger[^"']*["'][^>]*>(.*?)</div>""",
                        _visible_html(html))
    return " | ".join(_page_text(a) for a in alerts if _page_text(a))


AGENTMAIL_API = "https://api.agentmail.to/v0"


async def _wait_for_email(spec: dict, since: dt.datetime, key: str | None = None) -> tuple[bool, str]:
    key = key or os.getenv("AGENTMAIL_API_KEY")
    if not key:
        return False, "expect_email needs AGENTMAIL_API_KEY (an AgentMail inbox key) in .env"
    local, _, domain = spec["to"].partition("@")
    inbox = f"{local.split('+')[0]}@{domain}"  # name+tag@… is delivered to name@…
    # Filter by recipient and time on the server; subject on our side (AgentMail's subject
    # filter goes through a search index that lags behind new mail).
    params: dict[str, Any] = {"after": since.strftime("%Y-%m-%dT%H:%M:%SZ"),  # no microseconds
                              "limit": 50, "to": spec["to"]}
    want = f"subject {spec.get('subject')!r}" + (f" containing {spec['body']!r}" if spec.get("body") else "")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + float(spec.get("within", 180))
    headers = {"Authorization": f"Bearer {key}"}
    async with httpx.AsyncClient(base_url=f"{AGENTMAIL_API}/inboxes/{inbox}", headers=headers,
                                 timeout=30) as am:
        while True:
            r = await am.get("/messages", params=params)
            r.raise_for_status()
            for m in r.json().get("messages", []):
                if spec.get("subject", "").lower() not in (m.get("subject") or "").lower():
                    continue
                if not spec.get("body"):
                    return True, f"'{m.get('subject')}' arrived"
                full = (await am.get(f"/messages/{m['message_id']}")).json()
                text = f"{full.get('text') or ''} {full.get('html') or ''}"  # raw HTML: links count
                if spec["body"].lower() in text.lower():
                    return True, f"'{m.get('subject')}' arrived with {spec['body']!r}"
            if loop.time() > deadline:
                return False, f"no email to {spec['to']} with {want} within {spec.get('within', 180)} s"
            await asyncio.sleep(10)


async def _with_iframes(http: httpx.AsyncClient, r: httpx.Response) -> str:
    """Page HTML plus the HTML of same-server iframes (formr may render knitted
    Page/Endpage content in an iframe), so text checks see what a participant sees."""
    html = r.text
    for src in re.findall(r'<iframe[^>]*\ssrc="([^"]+)"', html)[:3]:
        target = r.url.join(unescape(src))
        if target.host == r.url.host:
            html += "\n" + (await http.get(target)).text
    return html


async def _state(client: FormrClient, run: str, code: str, with_id: bool = False) -> dict:
    s = await client.get_session(run, code)
    unit = s.get("current_unit") or {}
    st = {"position": s.get("position"), "unit_type": unit.get("type"),
          "unit": unit.get("description"), "ended": bool(s.get("ended"))}
    if with_id:  # the unit session: a new one means formr moved on, even to the same survey
        st["unit_session"] = unit.get("session_id")
    return st


async def run_scenario(client: FormrClient, run: str, scenario: dict,
                       http: httpx.AsyncClient | None = None) -> dict:
    code = await client.create_test_session(run)
    url = await participant_url(client, run)
    own = http is None
    http = http or httpx.AsyncClient(follow_redirects=True, timeout=60)
    log: list[str] = []
    ok = True
    page = ""
    started = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
    try:
        async def visit() -> str:
            r = await http.get(url, params={"code": code})
            return await _with_iframes(http, r)

        page = await visit()
        for i, step in enumerate(scenario.get("steps", []), 1):
            (kind, arg), = step.items()
            if kind == "visit":
                page = await visit()
                log.append(f"{i}. visit → {await _state(client, run, code)}")
            elif kind == "move_to":
                await client.session_action(run, code, "move_to_position", position=int(arg))
                page = await visit()
                log.append(f"{i}. move_to {arg} → {await _state(client, run, code)}")
            elif kind == "wait":
                await asyncio.sleep(min(float(arg), 300))
                log.append(f"{i}. waited {min(float(arg), 300):.0f} s")
            elif kind == "skip_wait":
                st = await _state(client, run, code)
                n = 0
                while st["unit_type"] in ("Pause", "Wait") and n < 10:
                    await client.session_action(run, code, "advance")
                    page = await visit()
                    st = await _state(client, run, code)
                    n += 1
                note = "" if n else f" (nothing to skip: the session is at a {st['unit_type']}, not a Pause/Wait)"
                log.append(f"{i}. skip_wait ({n} skipped){note} → {st}")
            elif kind in ("execute", "advance"):
                await client.session_action(run, code, kind)
                page = await visit()
                log.append(f"{i}. {kind} → {await _state(client, run, code)}")
            elif kind == "answer":
                form = _SurveyForm()
                form.feed(page)
                if not form.action:
                    st = await _state(client, run, code)
                    log.append(f"{i}. answer FAILED: no survey form on the page (session at {st})")
                    ok = False
                    break
                # Pages with none of the answered items (instructions, hidden calculations
                # that a browser would auto-submit) are submitted as they are, like a
                # participant clicking "next"; at most 5 such pages.
                passed, refused = 0, ""
                while form.action and arg and not (set(arg) & form.fields) and passed < 5:
                    pdata: dict[str, Any] = dict(form.hidden)
                    pdata.update({f: "" for f in form.text_fields})
                    if form.submit:
                        pdata[form.submit[0]] = form.submit[1]
                    resp = await http.post(form.action, data=pdata)
                    page = resp.text
                    if not resp.history:  # formr answers an accepted page with a redirect
                        refused = _refusal(page) or "formr showed the page again"
                        break
                    passed += 1
                    form = _SurveyForm()
                    form.feed(page)
                if refused:
                    ok = False
                    log.append(f"{i}. answer FAILED: a page without {sorted(arg)} came first and "
                               f"formr refused it as sent empty: {refused}")
                    break
                if passed:
                    log.append(f"{i}. passed {passed} page(s) without the answered items")
                if not form.action:
                    st = await _state(client, run, code)
                    log.append(f"{i}. answer FAILED: no survey form with {sorted(arg)} (session at {st})")
                    ok = False
                    break
                unknown = sorted(set(arg) - form.fields)
                if unknown:
                    # formr would store them (it saves posted values of any item of the
                    # survey), which a participant could never send.
                    st = await _state(client, run, code)
                    log.append(f"{i}. answer FAILED: not on this page: {unknown} (fields here: "
                               f"{sorted(form.fields)}). Answer each page in its own step; an item "
                               f"hidden by its showif has no field to answer (session at {st})")
                    ok = False
                    break
                data: dict[str, Any] = dict(form.hidden)
                # A browser sends every text-like field, empty or not; formr does not
                # accept a page with a field missing from the POST.
                data.update({f: "" for f in form.text_fields})
                for k, v in arg.items():
                    if isinstance(v, list):
                        data[f"{k}[]"] = [str(x) for x in v]
                    else:
                        data[k] = "" if v is None else str(v)
                if form.submit:
                    data[form.submit[0]] = form.submit[1]
                r = await http.post(form.action, data=data)
                page = await _with_iframes(http, r)
                st = await _state(client, run, code)
                if not r.history:  # formr answers an accepted page with a redirect (PRG)
                    ok = False
                    why = _refusal(page) or "formr showed the page again"
                    log.append(f"{i}. answer {arg} → refused: {why}")
                    break
                log.append(f"{i}. answer {arg} → {st}")
            elif kind == "expect":
                st = await _state(client, run, code)
                want = dict(arg)
                if want.get("unit_type") == "Endpage":  # formr reports Endpage as Page
                    want["unit_type"] = "Page"
                # Once a Stop Point has ended the session, formr reports no current unit:
                # take the type of the unit at the session's last position. (A run that ends
                # past its last unit without a Stop Point stays at that unit's position.)
                if st.get("unit_type") is None and st.get("ended"):
                    units = (await client.get_run_structure(run)).get("units", [])
                    at = next((u.get("type") for u in units if u.get("position") == st.get("position")), None)
                    st["unit_type"] = "Page" if at in ("Page", "Endpage") else None
                bad = [f"{k}: expected {v!r}, got {st.get(k)!r}"
                       for k, v in want.items() if k not in ("text", "no_text") and st.get(k) != v]
                if "text" in arg or "no_text" in arg:
                    page = await visit()
                    shown = _page_text(page)
                    if "text" in arg and _norm(arg["text"]) not in _norm(shown):
                        bad.append(f"text {arg['text']!r} not on page (page starts: {shown[:160]!r})")
                    if "no_text" in arg and _norm(arg["no_text"]) in _norm(shown):
                        at = _norm(shown).index(_norm(arg["no_text"]))
                        bad.append(f"text {arg['no_text']!r} is on the page: "
                                   f"{shown[max(0, at - 60):at + len(arg['no_text']) + 60]!r}")
                if bad:
                    ok = False
                    log.append(f"{i}. expect FAILED: " + "; ".join(bad))
                    break
                log.append(f"{i}. expect {arg} ✓")
            elif kind == "expect_email":
                key = getattr(client, "agentmail_key", None)  # the project's own, if it has one
                good, msg = await _wait_for_email(arg, started, key if isinstance(key, str) else None)
                log.append(f"{i}. expect_email {'✓ ' if good else 'FAILED: '}{msg}")
                if not good:
                    ok = False
                    break
            else:
                ok = False
                log.append(f"{i}. unknown step '{kind}'")
                break
    finally:
        if own:
            await http.aclose()
    return {"passed": ok, "session": code, "log": log}


def load_scenarios(run: str, name: str | None = None) -> dict[str, dict]:
    folder = run_dir(run) / "scenarios"
    if not folder.is_dir():
        raise FileNotFoundError(
            f"No scenarios for run '{run}'. Write them to {folder}/<name>.json "
            f"(format: see the formr skill, references/testing.md).")
    files = ([folder / f"{name}.json"] if name else
             sorted(f for f in folder.glob("*.json") if not f.name.startswith(".")))
    out = {}
    for f in files:
        if not f.exists():
            raise FileNotFoundError(f"Scenario not found: {f}")
        out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    return out


async def run_scenarios(client: FormrClient, run: str, name: str | None = None) -> str:
    scenarios = load_scenarios(run, name)
    results = {}
    for sname, sc in scenarios.items():
        try:
            results[sname] = await run_scenario(client, run, sc)
        except Exception as e:  # report and continue with the next scenario
            results[sname] = {"passed": False, "session": None, "log": [f"error: {e}"]}
    (run_dir(run) / "scenarios" / ".last-run.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8")
    passed = sum(r["passed"] for r in results.values())
    lines = [f"Run '{run}': {passed}/{len(results)} scenario(s) passed."]
    for sname, r in results.items():
        lines.append(f"{'✅' if r['passed'] else '❌'} {sname}"
                     + ("" if r["passed"] else f" (test session {r['session']})"))
        if not r["passed"]:
            lines += [f"    {entry}" for entry in r["log"]]
    return "\n".join(lines)
