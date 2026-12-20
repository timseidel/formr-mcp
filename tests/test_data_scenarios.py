"""Tests for data.py (pull_results, session_overview) and scenarios.py."""

import asyncio
import csv
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from formr_mcp import data, scenarios


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "formr")
    return tmp_path / "formr"


def _client(test_codes, real_codes, results):
    c = AsyncMock()

    async def list_sessions(name, testing=None, limit=10000):
        if testing is True:
            return [{"session": s, "testing": True} for s in test_codes]
        if testing is False:
            return [{"session": s, "testing": False} for s in real_codes]
        return ([{"session": s, "testing": True, "position": 10} for s in test_codes]
                + [{"session": s, "testing": False, "position": 20, "ended": "x"} for s in real_codes])

    c.list_sessions.side_effect = list_sessions
    c.get_results.return_value = results
    return c


RESULTS = {
    "intake": [
        {"session": "T1", "created": "2026-01-01", "age": "30"},
        {"session": "R1", "created": "2026-01-02", "age": "41"},
    ],
    "shuffles": [],
}


class TestPullResults:
    def test_default_pulls_only_test_sessions(self, ws):
        client = _client(["T1"], ["R1"], RESULTS)
        out = asyncio.run(data.pull_results(client, "my-run"))
        rows = list(csv.DictReader(open(ws / "my-run" / "data" / "intake.csv")))
        assert [r["session"] for r in rows] == ["T1"]
        assert "1 real session(s) NOT included" in out
        assert "41" not in out  # no values in the summary

    def test_include_real(self, ws):
        client = _client(["T1"], ["R1"], RESULTS)
        out = asyncio.run(data.pull_results(client, "my-run", include_real=True))
        rows = list(csv.DictReader(open(ws / "my-run" / "data" / "intake.csv")))
        assert {r["session"] for r in rows} == {"T1", "R1"}
        assert "test + REAL" in out

    def test_logs_access_and_writes_gitignore(self, ws):
        client = _client(["T1"], [], RESULTS)
        asyncio.run(data.pull_results(client, "my-run"))
        assert "pull_results" in (ws / "access.log").read_text()
        assert "*/data/" in (ws / ".gitignore").read_text()

    def test_no_rows(self, ws):
        client = _client([], ["R1"], RESULTS)
        out = asyncio.run(data.pull_results(client, "my-run"))
        assert "No matching rows" in out
        assert not (ws / "my-run" / "data" / "intake.csv").exists()

    def test_test_only_pull_removes_an_earlier_real_pulls_file(self, ws):
        """intake has real rows only: a test-only pull writes nothing for it, and must not
        leave the earlier pull's file (with R1's answers) in a folder it calls test-only."""
        client = _client([], ["R1"], RESULTS)
        asyncio.run(data.pull_results(client, "my-run", include_real=True))
        path = ws / "my-run" / "data" / "intake.csv"
        assert "R1" in path.read_text()
        out = asyncio.run(data.pull_results(client, "my-run"))
        assert not path.exists()
        assert "Removed" in out and "intake.csv" in out
        assert "removed=intake.csv" in (ws / "access.log").read_text()

    def test_file_the_server_has_no_rows_for_is_kept(self, ws):
        """Data deleted on the server, or the user's own file: the only copy, not ours to delete."""
        folder = ws / "my-run" / "data"
        folder.mkdir(parents=True)
        (folder / "old_survey.csv").write_text("session,x\nR9,1\n")
        client = _client(["T1"], ["R1"], RESULTS)
        out = asyncio.run(data.pull_results(client, "my-run"))
        assert (folder / "old_survey.csv").exists()
        assert "left as they are" in out and "old_survey.csv" in out

    def test_pull_of_some_surveys_leaves_the_others_files(self, ws):
        results = {**RESULTS, "followup": [{"session": "R1", "mood": "3"}]}
        client = _client(["T1"], ["R1"], results)
        asyncio.run(data.pull_results(client, "my-run", include_real=True))
        client.get_results.return_value = {"intake": RESULTS["intake"]}  # what surveys=[intake] returns
        out = asyncio.run(data.pull_results(client, "my-run", surveys=["intake"]))
        assert (ws / "my-run" / "data" / "followup.csv").exists()
        assert "followup.csv" not in out

    def test_rewritten_file_is_not_reported(self, ws):
        client = _client(["T1"], ["R1"], RESULTS)
        asyncio.run(data.pull_results(client, "my-run", include_real=True))
        out = asyncio.run(data.pull_results(client, "my-run"))
        rows = list(csv.DictReader(open(ws / "my-run" / "data" / "intake.csv")))
        assert [r["session"] for r in rows] == ["T1"]
        assert "Removed" not in out and "left as they are" not in out


class TestSessionOverview:
    def test_counts_and_no_real_codes(self, ws):
        client = _client(["T1"], ["R1"], {})
        out = asyncio.run(data.session_overview(client, "my-run"))
        assert "1 test, 1 real" in out
        assert "T1" in out and "R1" not in out


FORM_HTML = """
<form action="http://x/run/" method="post" class="form-horizontal main_formr_survey">
  <input type="hidden" name="_formr_code" value="CODE" />
  <input type="hidden" name="_item_views[shown][1]" />
  <input type="number" name="age" />
  <input type="radio" name="consent" value="1" />
  <input type="checkbox" name="hobbies[]" value="a" />
  <button type="submit" name="go" value="Go">Go</button>
</form>
<form class="form-inline form-ajax" action="http://x/run/monkey-bar/"><select name="new_position"></select></form>
"""


class TestSurveyForm:
    def test_parses_main_form_only(self):
        f = scenarios._SurveyForm()
        f.feed(FORM_HTML)
        assert f.action == "http://x/run/"
        assert f.hidden == [("_formr_code", "CODE")]
        assert f.fields == {"age", "consent", "hobbies"}
        assert f.submit == ("go", "Go")

    def test_showif_fields_not_sent_empty(self):
        # a browser disables a hidden showif item; formr re-checks showif on the server
        f = scenarios._SurveyForm()
        f.feed('<form class="main_formr_survey" action="/r/"><div class="item"><input name="support" type="radio" value="1"></div>'
               '<div class="form-group hidden" data-showif="support == 1"><div><input name="tips" type="text"></div></div>'
               '<div><input name="age" type="number"></div></form>')
        assert f.fields == {"support", "tips", "age"}
        assert f.text_fields == {"age"}


class TestRunUrl:
    def test_default_and_template(self, monkeypatch):
        monkeypatch.delenv("FORMR_RUN_URL", raising=False)
        assert scenarios.run_url("https://f.org/", "abc") == "https://f.org/abc/"
        monkeypatch.setenv("FORMR_RUN_URL", "https://{run}.formr.org/")
        assert scenarios.run_url("https://f.org/", "abc") == "https://abc.formr.org/"


class TestLoadScenarios:
    def test_ignores_dotfiles(self, ws):
        d = ws / "my-run" / "scenarios"
        d.mkdir(parents=True)
        (d / "a.json").write_text('{"steps": []}')
        (d / ".last-run.json").write_text("{}")
        assert list(scenarios.load_scenarios("my-run")) == ["a"]

    def test_missing_folder_explains_format(self, ws):
        with pytest.raises(FileNotFoundError, match="testing.md"):
            scenarios.load_scenarios("my-run")


class TestRunScenario:
    def _setup(self, positions, refuse_html=None):
        client = AsyncMock()
        client.base_url = "http://x/"
        client.get_run.return_value = {"link": "http://x/run/"}
        client.create_test_session.return_value = "CODE"
        calls = {"n": 0}

        async def get_session(run, code):
            # the last listed state repeats; each call is a new unit session
            pos, typ = positions[min(calls["n"], len(positions) - 1)]
            calls["n"] += 1
            return {"position": pos, "current_unit": {"type": typ, "session_id": calls["n"]},
                    "ended": None}

        client.get_session.side_effect = get_session
        posted = {}

        def handler(request: httpx.Request):
            if request.method == "POST":
                posted["body"] = request.content.decode()
                if refuse_html is not None:  # formr shows a refused page again, no redirect
                    return httpx.Response(200, text=refuse_html)
                return httpx.Response(302, headers={"Location": "http://x/run/next"})
            if request.url.path == "/run/next":
                return httpx.Response(200, text="<p>Thanks</p>")
            return httpx.Response(200, text=FORM_HTML)

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
        return client, http, posted

    def test_answer_then_expect_passes(self):
        client, http, posted = self._setup([(30, "Survey"), (30, "Survey")])
        sc = {"steps": [{"answer": {"age": 30, "hobbies": ["a"]}}, {"expect": {"position": 30}}]}
        r = asyncio.run(scenarios.run_scenario(client, "run", sc, http=http))
        assert r["passed"], r["log"]
        assert "age=30" in posted["body"] and "_formr_code=CODE" in posted["body"]
        assert "hobbies%5B%5D=a" in posted["body"] and "go=Go" in posted["body"]

    def test_refused_page_fails_with_formr_reason(self):
        refused = FORM_HTML.replace(
            '<input type="number" name="age" />',
            '<div class="form-group has-error"><span class="label label-danger hastooltip" '
            'title="You missed entering some required information"></span>'
            '<div class="hidden_debug_message hidden item_name"><span class="badge hastooltip">age</span>'
            '</div><input type="number" name="age" /></div>')
        client, http, _ = self._setup([(30, "Survey")], refuse_html=refused)
        sc = {"steps": [{"answer": {"consent": 1}}]}
        r = asyncio.run(scenarios.run_scenario(client, "run", sc, http=http))
        assert not r["passed"]
        assert "refused" in r["log"][-1] and "age: You missed entering some required information" in r["log"][-1]

    def test_items_not_on_the_page_are_not_posted(self):
        client, http, posted = self._setup([(30, "Survey")])
        sc = {"steps": [{"answer": {"age": 30, "attn_check": 1}}]}
        r = asyncio.run(scenarios.run_scenario(client, "run", sc, http=http))
        assert not r["passed"] and "not on this page: ['attn_check']" in r["log"][-1]
        assert "body" not in posted

    def test_disabled_inputs_are_not_sent(self):
        # formr disables the hidden placeholder of an item hidden by its showif (Item.php)
        f = scenarios._SurveyForm()
        f.feed('<form class="main_formr_survey" action="/r/"><input type="hidden" name="comf_alone" '
               'value="" disabled="disabled"><input type="text" name="why" disabled></form>')
        assert f.hidden == [] and f.fields == set() and f.text_fields == set()

    def test_expect_mismatch_fails(self):
        client, http, _ = self._setup([(50, "Page")])
        sc = {"steps": [{"expect": {"position": 40}}]}
        r = asyncio.run(scenarios.run_scenario(client, "run", sc, http=http))
        assert not r["passed"]
        assert "expected 40, got 50" in r["log"][-1]

    def test_endpage_matches_page(self):
        client, http, _ = self._setup([(50, "Page")])
        sc = {"steps": [{"expect": {"unit_type": "Endpage"}}]}
        r = asyncio.run(scenarios.run_scenario(client, "run", sc, http=http))
        assert r["passed"], r["log"]


class TestExpectEmail:
    def _patch(self, monkeypatch, messages, full):
        real = httpx.AsyncClient
        seen = {}

        def handler(request: httpx.Request):
            seen.setdefault("paths", []).append(request.url.path)
            if request.url.path.endswith("/messages"):
                seen["params"] = dict(request.url.params)
                return httpx.Response(200, json={"count": len(messages), "messages": messages})
            return httpx.Response(200, json=full)

        monkeypatch.setattr(scenarios.httpx, "AsyncClient",
                            lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
        monkeypatch.setenv("AGENTMAIL_API_KEY", "k")
        return seen

    def test_finds_matching_email_in_base_inbox(self, monkeypatch):
        import datetime as dt
        seen = self._patch(monkeypatch, [{"message_id": "m1", "subject": "Diary day 1 of 3"}],
                           {"text": "Hi Anna, your link: https://x/run/?code=abc"})
        ok, msg = asyncio.run(scenarios._wait_for_email(
            {"to": "box+t1@agentmail.to", "subject": "day 1", "body": "anna"},
            dt.datetime.now(dt.timezone.utc)))
        assert ok, msg
        assert "/inboxes/box@agentmail.to/messages" in seen["paths"][0]
        assert seen["params"]["to"] == "box+t1@agentmail.to"
        assert "subject" not in seen["params"]  # filtered locally

    def test_times_out(self, monkeypatch):
        import datetime as dt
        self._patch(monkeypatch, [], {})
        ok, msg = asyncio.run(scenarios._wait_for_email(
            {"to": "box@agentmail.to", "subject": "x", "within": 0}, dt.datetime.now(dt.timezone.utc)))
        assert not ok and "no email" in msg

    def test_needs_key(self, monkeypatch):
        import datetime as dt
        monkeypatch.delenv("AGENTMAIL_API_KEY", raising=False)
        ok, msg = asyncio.run(scenarios._wait_for_email({"to": "a@b.c"}, dt.datetime.now(dt.timezone.utc)))
        assert not ok and "AGENTMAIL_API_KEY" in msg


def test_page_text_skips_hidden_debug_messages():
    # test sessions carry hidden OpenCPU debugger alerts with the unit's Rmd source
    html = ("<div class='alert alert-info hidden_debug_message hidden'><div>2026-12-12: OpenCPU debugger</div>"
            "<textarea>Low stress: your score is below 3.5</textarea></div>"
            '<div class="main"><p>High stress: your score is 3.5 or above.</p></div>')
    text = scenarios._page_text(html)
    assert text == "High stress: your score is 3.5 or above."
    assert "Low stress" not in text


def test_errors_reads_formr_alerts():
    html = ("<div class='alert alert-danger'><i class='fa fa-bolt'></i> &nbsp;"
            '<button type="button" class="close">&times;</button>You missed 1 required item.</div>')
    assert "You missed 1 required item." in scenarios._errors(html)


def test_page_text_skips_showif_hidden_items():
    html = ('<div class="form-group item-tips hidden" data-showif="support == 1"><label>Which topic?</label>'
            '<div><input name="tips"></div></div><div class="form-group"><label>Your age</label></div>')
    assert scenarios._page_text(html) == "Your age"
    # shown (no hidden class): counts
    assert "Which topic?" in scenarios._page_text(html.replace(" hidden", ""))


def test_page_text_skips_test_bar_and_iframe_fallback():
    html = ('<div class="row"><div class="col-xs-12"><div class="monkey_bar"><a>abc (70)</a>'
            '<span>10 - (Survey) intake 20 - (SkipForward) to the goodbye page</span></div>'
            '<div class="modal fade monkey-bar-modal"><div>will be deleted!</div></div></div></div>'
            '<iframe src="/x">Your browser does not support iframes.</iframe><p>Your average mood: 2.0</p>')
    assert scenarios._page_text(html) == "Your average mood: 2.0"


def test_text_checks_ignore_typographic_quotes():
    assert scenarios._norm("We’re sorry") == scenarios._norm("We're SORRY")
