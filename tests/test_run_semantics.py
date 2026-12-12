"""Static checks derived from the run-semantics spec (formr v1.15.0, tested on the engine).

Each test builds the smallest run that triggers one check, and a variant that must not."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from formr_mcp.analysis import _check_branch_flow, _check_run_semantics


def survey(pos, name="s", **settings):
    return {"type": "Survey", "position": pos, "survey_data": {"name": name, "items": [], "settings": settings}}


def page(pos):
    return {"type": "Page", "position": pos, "body": "end"}


def skip(pos, cond, target, t="SkipForward", **kw):
    return {"type": t, "position": pos, "condition": cond, "if_true": target,
            "automatically_jump": 1, "automatically_go_on": 1, **kw}


def rules(units, settings=None):
    s = {"name": "t", "units": units}
    if settings is not None:
        s["settings"] = settings
    return [f["message"].rsplit("run-semantics ", 1)[-1].rstrip(")") for f in _check_run_semantics(s)]


def test_clean_run_has_no_findings():
    assert rules([survey(10), skip(20, "isTRUE(s$x > 3)", 40), page(30), page(40)]) == []


def test_last_unit_not_a_stop_point():
    assert "R-MOVE-2" in rules([survey(10)])
    assert "R-MOVE-2" not in rules([survey(10), page(20)])


def test_numeric_condition_is_a_computed_jump():
    assert "R-SKIP-5" in rules([skip(10, "nrow(diary)", 30), page(20), page(30)])
    assert "R-SKIP-5" in rules([skip(10, "40", 30), page(20), page(30)])
    # comparisons and the boolean 1/0 are fine
    assert "R-SKIP-5" not in rules([skip(10, "nrow(diary) < 3", 30), page(20), page(30)])
    assert "R-SKIP-5" not in rules([skip(10, "1", 30), page(20), page(30)])
    # a call followed by an operator is not a single call
    assert "R-SKIP-5" not in rules([skip(10, "sum(x) > 2", 30), page(20), page(30)])


def test_bare_value_condition():
    assert "R-SKIP-4" in rules([skip(10, "shuffle$group", 30), page(20), page(30)])
    assert "R-SKIP-4" not in rules([skip(10, "shuffle$group == 2", 30), page(20), page(30)])


def test_delayed_skip_flags():
    assert "R-SKIP-7" in rules([skip(10, "TRUE", 30, automatically_jump=0), page(20), page(30)])


def test_loop_without_waiting_unit():
    units = [{"type": "Shuffle", "position": 10, "groups": 2}, skip(20, "nrow(shuffle) < 3", 10, "SkipBackward"), page(30)]
    assert "R-EXEC-3" in rules(units)
    units[0] = survey(10)
    assert "R-EXEC-3" not in rules(units)


def test_too_many_automated_units_in_a_row():
    units = [skip(p, "FALSE", 999) for p in range(10, 130, 10)] + [page(130)]
    assert "R-EXEC-3" in rules(units)
    assert "R-EXEC-3" not in rules(units[1:])


def test_survey_in_timed_loop_needs_a_start_window():
    def loop(**st):
        return [survey(10, "intake"), {"type": "Pause", "position": 20, "wait_minutes": 60},
                survey(30, "diary", **st), skip(40, "nrow(diary) < 14", 20, "SkipBackward"), page(50)]
    assert rules(loop()).count("R-SURVEY-3") == 1               # no window at all
    assert rules(loop(expire_invitation_after=60)).count("R-SURVEY-3") == 1   # no grace/inactivity
    assert "R-SURVEY-3" not in rules(loop(expire_invitation_after=60, expire_after=15))
    # the intake is outside the loop and not flagged
    assert all("intake" not in m for m in [f["message"] for f in _check_run_semantics({"units": loop()})])


def test_wait_after_survey_jumps():
    units = [survey(10), {"type": "Wait", "position": 20, "wait_minutes": 60, "body": 40}, page(30), page(40)]
    assert "R-WAIT-1" in rules(units)
    units[0] = {"type": "Pause", "position": 10, "wait_minutes": 5}
    assert "R-WAIT-1" not in rules(units)


def test_wait_reached_through_a_loop_jumps():
    # the handbook's pwa-esm prompt loop shape (engine case C40)
    units = [survey(10, "schedule"),
             {"type": "Wait", "position": 20, "wait_minutes": 60, "body": 60},
             {"type": "PushMessage", "position": 30},
             {"type": "Wait", "position": 35, "wait_minutes": 20, "body": 40},
             survey(40, "prompt"), skip(50, "TRUE", 20, "SkipBackward"),
             survey(60, "selfreport"), skip(70, "TRUE", 20, "SkipBackward"), page(80)]
    msgs = [f["message"] for f in _check_run_semantics({"units": units}) if "R-WAIT-1" in f["message"]]
    assert len(msgs) == 1 and "position 20" in msgs[0]     # the response-window Wait (35) is fine
    # a Pause in front of the loop target makes the queue reach the Wait
    units.insert(1, {"type": "Pause", "position": 15, "wait_minutes": 1})
    for u in units:
        if u.get("if_true") == 20:
            u["if_true"] = 15
    assert not [f for f in _check_run_semantics({"units": units}) if "R-WAIT-1" in f["message"]]


def test_wait_target_is_reachable():
    units = [survey(10), {"type": "Wait", "position": 20, "wait_minutes": 60, "body": 40}, page(30), page(40)]
    unreachable = [f for f in _check_branch_flow({"units": units}) if "unreachable" in f["message"]]
    assert unreachable == []


def test_minutes_override_time_of_day():
    units = [{"type": "Pause", "position": 10, "wait_minutes": 60, "wait_until_time": "20:00"}, page(20)]
    assert "R-PAUSE-1" in rules(units)
    units[0]["wait_minutes"] = None
    assert "R-PAUSE-1" not in rules(units)


def test_cron_only_email_after_survey():
    units = [survey(10), {"type": "Email", "position": 20, "cron_only": 1}, page(30)]
    assert "R-EMAIL-1" in rules(units)
    units[0] = {"type": "Pause", "position": 10, "wait_minutes": 60}
    assert "R-EMAIL-1" not in rules(units)


def test_cron_disabled_with_pauses():
    units = [{"type": "Pause", "position": 10, "wait_minutes": 60}, page(20)]
    assert "R-QUEUE-1" in rules(units, {"cron_active": 0})
    assert "R-QUEUE-1" not in rules(units, {"cron_active": 1})
    assert "R-QUEUE-1" not in rules(units, {})   # unknown: say nothing


def test_self_completing_survey_in_timed_loop_not_flagged():
    # engine-tested: a survey of calculate + submit items completes in whatever request reaches
    # it, so it never waits for an invitation
    state = {"type": "Survey", "position": 30, "survey_data": {"name": "state", "settings": {}, "items": [
        {"type": "calculate", "name": "st", "value": "1"}, {"type": "submit", "name": "go"}]}}
    units = [survey(10, "intake"), {"type": "Pause", "position": 20, "wait_minutes": 60},
             state, skip(40, "TRUE", 20, "SkipBackward"), page(50)]
    assert "R-SURVEY-3" not in rules(units)
    state["survey_data"]["items"].append({"type": "number", "name": "mood"})
    assert "R-SURVEY-3" in rules(units)


def _scored(cond, custom_r):
    s = survey(10, "st")
    s["survey_data"]["items"] = [{"name": f"stress_{i}", "type": "rating_button"} for i in (1, 2, 3)]
    return rules([s, skip(20, cond, 40), page(30), page(40)], {"custom_r": custom_r})


SCORE = "score <- function(d) {\n  # d$ignored_in_comment\n  mean(c(d$stress_1, d$stress_2, 6 - d$stress_3))\n}"


def test_custom_r_with_whole_survey():
    assert "R-DATA-1" in _scored("isTRUE(score(st) > 3)", SCORE)
    # [[ ]] access and one-line functions count too
    assert "R-DATA-1" in _scored("isTRUE(score(st) > 3)", "score = function(d) mean(d[['stress_1']])")


def test_custom_r_columns_named_or_not_survey():
    # every column the function reads is named in the unit's code
    assert "R-DATA-1" not in _scored("isTRUE(score(st) > 3) # st$stress_1 st$stress_2 st$stress_3", SCORE)
    # the scale stem names all its items (formr's getRunDataNeeded)
    assert "R-DATA-1" not in _scored("isTRUE(score(st) > 3) # stress", SCORE)
    # columns passed, not the survey
    assert "R-DATA-1" not in _scored("isTRUE(score(data.frame(a = st$stress_1)) > 3)", SCORE)
    # a function that reads no columns of its argument
    assert "R-DATA-1" not in _scored("isTRUE(n(st) > 3)", "n <- function(d) nrow(d)")


def test_wait_names_every_survey_that_reaches_it():
    wait = {"type": "Wait", "position": 40, "wait_minutes": 60, "body": 10}
    units = [survey(10, "a"), skip(20, "isTRUE(a$x == 1)", 40), survey(30, "b"), wait, page(50)]
    msgs = [f["message"] for f in _check_run_semantics({"units": units}) if "R-WAIT-1" in f["message"]]
    assert len(msgs) == 1 and "positions 10, 30" in msgs[0] and "any of them" in msgs[0]


class TestPlaceholders:
    """{{login_link}} & co. are filled only in Email, External and Page/Endpage
    (probed on formr v1.16.1: a Pause body and a survey label show them as written)."""

    def _msgs(self, units):
        from formr_mcp.analysis import analyze_structure
        return [f["message"] for f in analyze_structure({"units": units})
                if "placeholders" in f["message"]]

    def test_pause_body(self):
        msgs = self._msgs([
            {"type": "Pause", "position": 10, "wait_minutes": 5,
             "body": "Your link: {{login_link}}"},
            {"type": "Endpage", "position": 20, "body": "Bye"}])
        assert len(msgs) == 1 and "Pause at position 10" in msgs[0] and ".formr$login_link" in msgs[0]

    def test_survey_label_escaped_for_markdown(self):
        msgs = self._msgs([
            {"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
                {"type": "note", "name": "n", "label": "Code: \\{\\{login_code\\}\\}"},
                {"type": "submit", "name": "go", "label": "Go"}]}},
            {"type": "Endpage", "position": 20, "body": "Bye"}])
        assert len(msgs) == 1 and "item 'n'" in msgs[0] and ".formr$login_code" in msgs[0]

    def test_filled_units_and_r_are_fine(self):
        assert self._msgs([
            {"type": "Email", "position": 10, "subject": "Hi", "body": "{{login_link}}"},
            {"type": "Pause", "position": 20, "wait_minutes": 5,
             "body": "[your link](`r .formr$login_link`)"},
            {"type": "Endpage", "position": 30, "body": "Again: {{login_link}}"}]) == []


def test_constant_true_skip_has_no_fall_through():
    """SkipBackward TRUE never continues at the next position: what follows it is reached
    only by its own branch, not from the survey before the skip (review 2026-12-12)."""
    from formr_mcp.analysis import analyze_structure
    units = [
        {"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
            {"type": "text", "name": "x", "label": "x"}, {"type": "submit", "name": "go", "label": "Go"}]}},
        {"type": "Pause", "position": 20, "wait_minutes": 60, "body": "wait"},
        {"type": "SkipBackward", "position": 30, "condition": "TRUE", "if_true": 10},
        {"type": "Email", "position": 40, "subject": "Hi", "body": "{{login_link}}", "cron_only": 1},
        {"type": "Wait", "position": 50, "wait_minutes": 60, "body": 60},
        {"type": "Endpage", "position": 60, "body": "Bye"},
    ]
    msgs = [f["message"] for f in analyze_structure({"units": units, "settings": {"cron_active": 1}})]
    assert not any("R-EMAIL-1" in m or "R-WAIT-1" in m for m in msgs), msgs
    assert any("Position 40" in m and "unreachable" in m for m in msgs), msgs


def test_computed_jump_targets_are_not_unreachable():
    from formr_mcp.analysis import analyze_structure
    units = [
        {"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
            {"type": "text", "name": "x", "label": "x"}, {"type": "submit", "name": "go", "label": "Go"}]}},
        {"type": "SkipForward", "position": 20, "condition": "route(s)", "if_true": 90},
        {"type": "SkipBackward", "position": 30, "condition": "TRUE", "if_true": 10},
        {"type": "Pause", "position": 40, "wait_minutes": 60, "body": "morning"},
        {"type": "SkipBackward", "position": 50, "condition": "TRUE", "if_true": 10},
        {"type": "Endpage", "position": 90, "body": "Bye"},
    ]
    msgs = [f["message"] for f in analyze_structure({"units": units, "settings": {"cron_active": 1}})]
    assert not any("unreachable" in m for m in msgs), msgs


def test_placeholder_used_inside_external_r_code():
    from formr_mcp.analysis import _check_placeholders
    units = [{"type": "External", "position": 80,
              "address": 'ok <- httr::GET(sms_url, query = list(text = "{{login_link}}"))\nFALSE'},
             {"type": "External", "position": 90, "address": 'paste0("https://x.org/?c=", "{{login_code}}")'}]
    assert [f["location"] for f in _check_placeholders(units)] == ["External at position 80"]
