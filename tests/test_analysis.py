import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from formr_mcp.analysis import (
    _check_branch_flow,
    _check_common_mistakes,
    _check_item_consistency,
    _check_variable_references,
    _extract_r_expressions,
    _validate_r_syntax,
    analyze_run,
)


def _make_structure(units: list[dict], name: str = "test") -> dict:
    return {"name": name, "units": units}


def _make_survey(name: str, pos: int, items: list[dict]) -> dict:
    return {
        "type": "Survey",
        "position": pos,
        "description": name,
        "special": "",
        "survey_data": {
            "name": name,
            "items": items,
            "settings": {},
        },
    }


def _make_branch(condition: str, if_true: int, pos: int) -> dict:
    return {
        "type": "SkipForward",
        "position": pos,
        "condition": condition,
        "if_true": if_true,
        "automatically_jump": 1,
        "automatically_go_on": 1,
    }


class TestExtractRExpressions:
    def test_extracts_condition(self):
        structure = _make_structure([
            _make_branch("age >= 18", 30, 10),
        ])
        exprs = _extract_r_expressions(structure)
        assert len(exprs) == 1
        assert exprs[0]["expr"] == "age >= 18"
        assert exprs[0]["type"] == "condition"

    def test_extracts_showif(self):
        items = [
            {"type": "number", "name": "age", "showif": "consent == 1"},
        ]
        structure = _make_structure([_make_survey("demo", 10, items)])
        exprs = _extract_r_expressions(structure)
        assert len(exprs) == 1
        assert exprs[0]["expr"] == "consent == 1"
        assert "showif" in exprs[0]["type"]

    def test_extracts_calculate_value(self):
        items = [
            {"type": "calculate", "name": "score", "value": "mean(c(a, b, c))"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        exprs = _extract_r_expressions(structure)
        assert len(exprs) == 1
        assert exprs[0]["expr"] == "mean(c(a, b, c))"
        assert exprs[0]["type"] == "value"

    def test_skips_sticky_value(self):
        items = [
            {"type": "text", "name": "name", "value": "sticky"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        exprs = _extract_r_expressions(structure)
        assert len(exprs) == 0

    def test_extracts_js_only_showif(self):
        items = [
            {"type": "number", "name": "x", "showif": "//js_only\nnr_friends >= 1"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        exprs = _extract_r_expressions(structure)
        assert len(exprs) == 1
        assert "js_only" in exprs[0]["type"]

    def test_extracts_pause_relative_to(self):
        structure = _make_structure([
            {"type": "Pause", "position": 20, "relative_to": "time_passed(minutes = 5)"},
        ])
        exprs = _extract_r_expressions(structure)
        assert len(exprs) == 1
        assert exprs[0]["type"] == "relative_to"


class TestValidateRSyntax:
    def test_valid_expression(self):
        results = _validate_r_syntax(["age >= 18"])
        if not results:
            pytest.skip("R not available")
        assert results["age >= 18"] is None

    def test_invalid_expression(self):
        results = _validate_r_syntax(["age >="])
        if not results:
            pytest.skip("R not available")
        assert results["age >="] is not None

    def test_complex_valid_expression(self):
        expr = "if (isTRUE(testerledigen1 == 0 | testerledigen1 == 1)) { 1 } else { 0 }"
        results = _validate_r_syntax([expr])
        if not results:
            pytest.skip("R not available")
        assert results[expr] is None


class TestVariableReferences:
    def test_valid_reference(self):
        items = [
            {"type": "mc", "name": "consent", "choices": {"1": "Yes"}},
            {"type": "number", "name": "age", "showif": "demo$consent == 1"},
        ]
        structure = _make_structure([_make_survey("demo", 10, items)])
        findings = _check_variable_references(structure)
        assert len(findings) == 0

    def test_missing_survey(self):
        items = [
            {"type": "number", "name": "x", "showif": "nonexistent$var == 1"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        findings = _check_variable_references(structure)
        assert len(findings) == 1
        assert findings[0]["severity"] == "error"
        assert "nonexistent" in findings[0]["message"]

    def test_missing_item_in_existing_survey(self):
        items = [
            {"type": "mc", "name": "consent", "choices": {"1": "Yes"}},
            {"type": "number", "name": "age", "showif": "survey$missing_var == 1"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        findings = _check_variable_references(structure)
        assert len(findings) == 1
        assert findings[0]["severity"] == "error"
        assert "missing_var" in findings[0]["message"]

    def test_builtin_table_not_flagged(self):
        items = [
            {"type": "number", "name": "x", "showif": "nrow(survey_unit_sessions) > 0"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        findings = _check_variable_references(structure)
        assert len(findings) == 0

    def test_system_column_not_flagged(self):
        items = [
            {"type": "number", "name": "x", "showif": "baseline$created"},
        ]
        structure = _make_structure([
            _make_survey("baseline", 10, [{"type": "mc", "name": "age", "choices": {"1": "Yes"}}]),
            _make_survey("other", 20, items),
        ])
        findings = _check_variable_references(structure)
        assert len(findings) == 0

    def test_modified_system_column_not_flagged(self):
        items = [
            {"type": "number", "name": "x", "showif": "esm$modified"},
        ]
        structure = _make_structure([
            _make_survey("esm", 10, [{"type": "mc", "name": "mood", "choices": {"1": "Good"}}]),
            _make_survey("other", 20, items),
        ])
        findings = _check_variable_references(structure)
        assert len(findings) == 0


class TestBranchFlow:
    def test_valid_branch(self):
        structure = _make_structure([
            _make_survey("survey", 10, []),
            _make_branch("age >= 18", 30, 20),
            {"type": "Endpage", "position": 30, "body": "end"},
        ])
        findings = _check_branch_flow(structure)
        assert len(findings) == 0

    def test_invalid_if_true(self):
        structure = _make_structure([
            _make_survey("survey", 10, []),
            _make_branch("age >= 18", 999, 20),
        ])
        findings = _check_branch_flow(structure)
        assert any(f["severity"] == "error" and "999" in f["message"] for f in findings)

    def test_first_unit_is_endpage(self):
        structure = _make_structure([
            {"type": "Endpage", "position": 10, "body": "end"},
        ])
        findings = _check_branch_flow(structure)
        assert any(f["severity"] == "error" and "first unit" in f["message"].lower() for f in findings)


class TestItemConsistency:
    def test_empty_calculate_value(self):
        items = [
            {"type": "calculate", "name": "score", "value": ""},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        findings = _check_item_consistency(structure)
        assert any("empty value" in f["message"] for f in findings)

    def test_valid_choice_list_reference(self):
        items = [
            {"type": "mc_heading", "name": "likert5", "choices": {"1": "SD", "5": "SA"}},
            {"type": "mc", "name": "item1", "choice_list": "likert5"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        findings = _check_item_consistency(structure)
        missing_ref = [f for f in findings if "choice_list" in f["message"]]
        assert len(missing_ref) == 0

    def test_missing_choice_list_reference(self):
        items = [
            {"type": "mc", "name": "item1", "choice_list": "nonexistent"},
        ]
        structure = _make_structure([_make_survey("survey", 10, items)])
        findings = _check_item_consistency(structure)
        assert any("nonexistent" in f["message"] for f in findings)


class TestCommonMistakes:
    def test_assignment_in_condition(self):
        structure = _make_structure([
            _make_branch("age = 18", 30, 10),
        ])
        findings = _check_common_mistakes(structure)
        assert any("assignment" in f["message"].lower() or "=)" in f["message"] for f in findings)

    def test_equality_comparison_not_flagged(self):
        structure = _make_structure([
            _make_branch("age == 18", 30, 10),
        ])
        findings = _check_common_mistakes(structure)
        assert not any("assignment" in f["message"].lower() for f in findings)

    def test_named_function_argument_not_flagged(self):
        structure = _make_structure([
            _make_branch("floor(as.numeric(difftime(now(), baseline$created, units='days'))) != 4", 30, 10),
        ])
        findings = _check_common_mistakes(structure)
        assert not any("assignment" in f["message"].lower() for f in findings)


    @pytest.mark.parametrize("cond", [
        "length(em) = 0 || is.na(em)",
        "em <- tail(intake$email, 1)\nlength(em) = 0",
        "consent$agree = 1",
        "val = last(x$y)\nval = 1",
    ])
    def test_assignment_flagged(self, cond):
        findings = _check_common_mistakes(_make_structure([_make_branch(cond, 30, 10)]))
        assert any("assignment" in f["message"] for f in findings), cond

    @pytest.mark.parametrize("cond", [
        "val = last(x$y)\nlength(val) == 0 || !(val %in% 'is_phone')",
        "!back_to_back(ping,\n   created  = ping$created,\n   n = 3)",
        "tryCatch(x$y > 1, error = function(e) FALSE)",
        "x$y == 'a=b' # note: a = b",
        "x$y >= 2 && x$z <= 3 && x$w != 1",
    ])
    def test_assignment_not_flagged(self, cond):
        findings = _check_common_mistakes(_make_structure([_make_branch(cond, 30, 10)]))
        assert not any("assignment" in f["message"] for f in findings), cond


class TestBlindSurveys:
    def test_unknown_survey_not_reported_when_a_survey_is_not_embedded(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "study_id": 5},
            _make_branch("isTRUE(intake$age >= 18)", 30, 20),
            {"type": "Endpage", "position": 30},
        ])
        assert not any("intake" in f["message"] for f in _check_variable_references(structure))

    def test_unknown_survey_reported_when_all_embedded(self):
        structure = _make_structure([
            _make_survey("screen", 10, [{"type": "number", "name": "age"}]),
            _make_branch("isTRUE(intake$age >= 18)", 30, 20),
        ])
        assert any("intake" in f["message"] for f in _check_variable_references(structure))

    def test_system_column_of_unknown_survey_reported(self):
        structure = _make_structure([
            _make_survey("diary", 10, [{"type": "number", "name": "mood"}]),
            _make_branch("nrow(diar$ended) > 3", 30, 20),
        ])
        assert any("diar" in f["message"] for f in _check_variable_references(structure))


class TestAnalyzeRun:
    def test_file_not_found(self):
        with pytest.raises(FileNotFoundError, match="No local file"):
            analyze_run("nonexistent-run-xyz")

    def test_invalid_name(self):
        with pytest.raises(ValueError, match="Invalid run name"):
            analyze_run("../../etc/passwd")


class TestPageEndpageBlocking:
    def test_screen_out_endpage_reached_by_branch_is_fine(self):
        """Classic screen-out: branch jumps past an Endpage. Nothing is unreachable."""
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "screening"},
            _make_branch("screening$eligible==1", 40, 20),
            {"type": "Endpage", "position": 30, "body": "Not eligible"},
            {"type": "Survey", "position": 40, "description": "consent"},
            {"type": "Endpage", "position": 50, "body": "Thank you"},
        ])
        findings = _check_branch_flow(structure)
        assert not [f for f in findings if "unreachable" in f["message"]]

    def test_unit_after_endpage_without_branch_is_unreachable(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Endpage", "position": 20, "body": "Goodbye"},
            {"type": "Survey", "position": 30, "description": "orphan"},
        ])
        findings = _check_branch_flow(structure)
        msgs = [f["message"] for f in findings if "unreachable" in f["message"]]
        assert len(msgs) == 1 and "Position 30" in msgs[0]

    def test_endpage_at_end_no_warning(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Endpage", "position": 20, "body": "Goodbye"},
        ])
        findings = _check_branch_flow(structure)
        endpage_warnings = [f for f in findings if "permanently ends" in f["message"]]
        # Endpage at 20 is the last unit, no unit after it
        assert len(endpage_warnings) == 0


class TestWaitBodyCheck:
    def test_wait_body_non_numeric_warns(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Wait", "position": 20, "body": "Click here to continue", "wait_minutes": 60},
            {"type": "Survey", "position": 30, "description": "next survey"},
        ])
        findings = _check_branch_flow(structure)
        wait_errors = [f for f in findings if "Wait body" in f["message"]]
        assert len(wait_errors) == 1
        assert "integer position number" in wait_errors[0]["message"]

    def test_wait_body_valid_position_ok(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Wait", "position": 20, "body": 30, "wait_minutes": 60},
            {"type": "Email", "position": 25, "description": "reminder", "cron_only": 1},
            {"type": "Survey", "position": 30, "description": "ESM"},
        ])
        findings = _check_branch_flow(structure)
        wait_errors = [f for f in findings if "Wait body" in f["message"]]
        assert len(wait_errors) == 0

    def test_wait_body_invalid_position_warns(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Wait", "position": 20, "body": 99, "wait_minutes": 60},
            {"type": "Survey", "position": 30, "description": "ESM"},
        ])
        findings = _check_branch_flow(structure)
        wait_warnings = [f for f in findings if "Wait body" in f["message"]]
        assert len(wait_warnings) == 1
        assert "not a valid position" in wait_warnings[0]["message"]


class TestEmailBodyRextraction:
    def test_inline_r_in_email_body(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Email", "position": 20, "body": "Dear `r ifelse(survey$gender==1, 'Mr', 'Ms')`, ..."},
            {"type": "Endpage", "position": 30, "body": "Done"},
        ])
        sources = _extract_r_expressions(structure)
        email_r = [s for s in sources if s["type"] == "knitr_inline" and "Email" in s["location"]]
        assert len(email_r) >= 1

    def test_inline_r_in_pause_body(self):
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Pause", "position": 20, "body": "Progress: `r nrow(diary)` entries done", "wait_minutes": 60},
            {"type": "Endpage", "position": 30, "body": "Done"},
        ])
        sources = _extract_r_expressions(structure)
        pause_r = [s for s in sources if s["type"] == "knitr_inline" and "Pause" in s["location"]]
        assert len(pause_r) >= 1

    def test_extracts_knitr_chunk_in_page_body(self):
        # Regression: a real ```{r} fenced chunk must be extracted, not just inline `r ...`.
        body = "Results:\n\n```{r echo=FALSE}\nlibrary(dplyr)\ntally <- count(df, item)\n```\n"
        structure = _make_structure([
            {"type": "Survey", "position": 10, "description": "survey"},
            {"type": "Endpage", "position": 20, "body": body},
        ])
        sources = _extract_r_expressions(structure)
        chunks = [s for s in sources if s["type"] == "knitr_chunk"]
        assert len(chunks) == 1
        assert "tally <- count(df, item)" in chunks[0]["expr"]

    def test_extracts_knitr_chunk_in_note_label(self):
        items = [{
            "type": "note",
            "name": "live_table",
            "label": "Live tally:\n\n```{r message=FALSE}\nknitr::kable(tally)\n```\n",
        }]
        structure = _make_structure([_make_survey("feedback", 10, items)])
        sources = _extract_r_expressions(structure)
        chunks = [s for s in sources if s["type"] == "knitr_chunk"]
        assert len(chunks) == 1
        assert "knitr::kable(tally)" in chunks[0]["expr"]


class TestCustomPagingForbidden:
    def _make_survey_with_settings(self, name, pos, items, settings):
        return {
            "type": "Survey",
            "position": pos,
            "description": name,
            "special": "",
            "survey_data": {
                "name": name,
                "items": items,
                "settings": settings,
            },
        }

    def test_use_paging_nonzero_flagged(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_with_settings("demo", 10, items, {"use_paging": 1})
        structure = _make_structure([unit])
        findings = _check_item_consistency(structure)
        paging_errors = [f for f in findings if "use_paging" in f["message"]]
        assert len(paging_errors) == 1
        assert paging_errors[0]["severity"] == "error"

    def test_use_paging_zero_ok(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_with_settings("demo", 10, items, {"use_paging": 0})
        structure = _make_structure([unit])
        findings = _check_item_consistency(structure)
        paging_errors = [f for f in findings if "use_paging" in f["message"]]
        assert len(paging_errors) == 0

    def test_page_items_flagged(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_with_settings("demo", 10, items, {"page_items": ["item1"]})
        structure = _make_structure([unit])
        findings = _check_item_consistency(structure)
        pi_errors = [f for f in findings if "page_items" in f["message"]]
        assert len(pi_errors) == 1
        assert pi_errors[0]["severity"] == "error"

    def test_no_settings_ok(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = {
            "type": "Survey",
            "position": 10,
            "description": "demo",
            "special": "",
            "survey_data": {
                "name": "demo",
                "items": items,
            },
        }
        structure = _make_structure([unit])
        findings = _check_item_consistency(structure)
        paging_errors = [f for f in findings if "use_paging" in f["message"]]
        assert len(paging_errors) == 0


class TestMaterialDesignCheck:
    def test_use_material_design_one_flagged(self):
        structure = _make_structure([], name="test")
        structure["settings"] = {"use_material_design": 1}
        findings = _check_common_mistakes(structure)
        md_errors = [f for f in findings if "use_material_design" in f["message"]]
        assert len(md_errors) == 1
        assert md_errors[0]["severity"] == "error"

    def test_use_material_design_zero_ok(self):
        structure = _make_structure([], name="test")
        structure["settings"] = {"use_material_design": 0}
        findings = _check_common_mistakes(structure)
        md_errors = [f for f in findings if "use_material_design" in f["message"]]
        assert len(md_errors) == 0

    def test_use_material_design_absent_ok(self):
        structure = _make_structure([], name="test")
        findings = _check_common_mistakes(structure)
        md_errors = [f for f in findings if "use_material_design" in f["message"]]
        assert len(md_errors) == 0

class TestExportedNumericFields:
    def test_numeric_value_and_condition_do_not_crash(self):
        # formr exports may store constants as numbers
        items = [{"type": "calculate", "name": "c", "value": 1},
                 {"type": "number", "name": "n", "value": 0, "showif": 1}]
        structure = _make_structure([
            _make_survey("s", 10, items),
            {"type": "SkipForward", "position": 20, "condition": 1, "if_true": 30},
            {"type": "Pause", "position": 25, "relative_to": 5, "wait_until_time": 0},
            {"type": "Endpage", "position": 30, "body": "end"},
        ])
        for check in (_check_variable_references, _check_common_mistakes, _check_item_consistency):
            check(structure)
        assert any(e["expr"] == "1" for e in _extract_r_expressions(structure))


class TestSharedChoiceLists:
    def test_list_defined_by_choice_list_name(self):
        items = [{"type": "mc", "name": "q1", "choice_list": "agree", "choices": {"1": "no", "2": "yes"}},
                 {"type": "mc", "name": "q2", "choice_list": "agree"}]
        findings = _check_item_consistency(_make_structure([_make_survey("s", 10, items)]))
        assert not [f for f in findings if "agree" in f["message"]]

    def test_undefined_list_reported(self):
        items = [{"type": "mc", "name": "q1", "choice_list": "agree"},
                 {"type": "mc", "name": "q2", "choice_list": "agree"}]
        findings = _check_item_consistency(_make_structure([_make_survey("s", 10, items)]))
        assert [f for f in findings if "'agree' (used by q1, q2)" in f["message"]]
