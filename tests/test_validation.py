import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from formr_mcp.validation import validate_survey_data, validate_structure


class TestSurveyDataSettings:
    def _make_survey_unit(self, name, items, settings=None):
        unit = {
            "type": "Survey",
            "position": 10,
            "description": name,
            "special": "",
            "survey_data": {
                "name": name,
                "items": items,
            },
        }
        if settings is not None:
            unit["survey_data"]["settings"] = settings
        return unit

    def test_use_paging_nonzero_rejected(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items, {"use_paging": 1})
        errors = validate_structure({"units": [unit]})
        paging_errors = [e for e in errors if "use_paging" in e]
        assert len(paging_errors) == 1
        assert "must be 0 or omitted" in paging_errors[0]

    def test_use_paging_zero_accepted(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items, {"use_paging": 0})
        errors = validate_structure({"units": [unit]})
        paging_errors = [e for e in errors if "use_paging" in e]
        assert len(paging_errors) == 0

    def test_use_paging_absent_accepted(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items)
        errors = validate_structure({"units": [unit]})
        paging_errors = [e for e in errors if "use_paging" in e]
        assert len(paging_errors) == 0

    def test_page_items_rejected(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items, {"page_items": ["item1"]})
        errors = validate_structure({"units": [unit]})
        pi_errors = [e for e in errors if "page_items" in e]
        assert len(pi_errors) == 1
        assert "not supported" in pi_errors[0]

    def test_both_forbidden_settings_rejected(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items, {"use_paging": 1, "page_items": ["n1"]})
        errors = validate_structure({"units": [unit]})
        assert len(errors) >= 2

    def test_valid_settings_accepted(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items, {
            "add_percentage_points": 1,
            "enable_instant_validation": 0,
            "unlinked": 0,
        })
        errors = validate_structure({"units": [unit]})
        forbidden_errors = [e for e in errors if "use_paging" in e or "page_items" in e]
        assert len(forbidden_errors) == 0

    def test_use_paging_string_value_rejected(self):
        items = [{"type": "note", "name": "n1", "label": "Hi", "optional": 1}]
        unit = self._make_survey_unit("demo", items, {"use_paging": "1"})
        errors = validate_structure({"units": [unit]})
        paging_errors = [e for e in errors if "use_paging" in e]
        assert len(paging_errors) == 1

# --- item names, as formr checks them ---------------------------------------------

from formr_mcp.validation import missing_after_upload  # noqa: E402


def _survey(*names):
    return {"name": "s", "items": [{"type": "number", "name": n} for n in names]}


@pytest.mark.parametrize("name", ["x", "n", "1abc", "_a", "my-item", "my.item", "my item", "a" * 65])
def test_invalid_item_names_rejected(name):
    errors = validate_survey_data(_survey(name), "Unit 10")
    assert any("invalid name" in e for e in errors), errors


@pytest.mark.parametrize("name", ["ab", "age", "mood_1", "Q1a", "a" * 64])
def test_valid_item_names_accepted(name):
    assert validate_survey_data(_survey(name), "Unit 10") == []


@pytest.mark.parametrize("name", ["created", "ended", "iteration", "session_id", "Ended", "Created", "expired"])
def test_reserved_item_names_rejected(name):
    errors = validate_survey_data(_survey(name), "Unit 10")
    assert any("reserved" in e for e in errors), errors


def test_duplicate_item_names_rejected_case_insensitively():
    errors = validate_survey_data(_survey("age", "Age"), "Unit 10")
    assert any("duplicate" in e for e in errors), errors


def _run(*surveys):
    return {"units": [{"type": "Survey", "position": 10 * (i + 1), "survey_data": s}
                      for i, s in enumerate(surveys)]}


def test_missing_after_upload_all_present():
    sent = _run(_survey("age", "mood"))
    assert missing_after_upload(sent, sent) == []


def test_missing_after_upload_empty_survey():
    sent = _run(_survey("age", "mood"))
    got = _run({"name": "s", "items": []})
    assert missing_after_upload(sent, got) == ["survey 's' has no items: formr rejected it"]


def test_missing_after_upload_lost_items_and_missing_survey():
    sent = _run(_survey("age", "mood"), {"name": "t", "items": [{"type": "note", "name": "hi"}]})
    got = _run(_survey("age"))
    assert missing_after_upload(sent, got) == ["survey 's' lost items: mood",
                                               "survey 't' is missing from the run"]


@pytest.mark.parametrize("name", ["id", "ID", "Id"])
def test_id_is_not_reserved(name):
    # engine-tested: the results table has no id column, so formr accepts it
    assert validate_survey_data(_survey(name), "Unit 10") == []


def test_undefined_choice_list_rejected():
    sd = {"name": "s", "items": [{"type": "rating_button", "name": "a1", "choice_list": "agree"},
                                 {"type": "rating_button", "name": "a2", "choice_list": "agree"}]}
    errors = validate_survey_data(sd, "Unit 10")
    assert any("choice_list 'agree' (used by a1, a2) is not defined" in e for e in errors), errors


def test_shared_choice_list_accepted():
    sd = {"name": "s", "items": [
        {"type": "mc", "name": "a1", "choice_list": "agree", "choices": {"1": "no", "2": "yes"}},
        {"type": "mc", "name": "a2", "choice_list": "agree"},
        {"type": "mc", "name": "likert", "choices": {"1": "lo", "5": "hi"}},
        {"type": "mc", "name": "a3", "choice_list": "likert"}]}
    assert validate_survey_data(sd, "Unit 10") == []


def test_generated_choice_types_need_no_choices():
    # range_ticks and rating_button build their choices from type_options (formr setMoreOptions)
    sd = {"name": "s", "items": [{"type": "range_ticks", "name": "mood", "type_options": "1,100,1"},
                                 {"type": "rating_button", "name": "agree", "type_options": "1,5,1"}]}
    assert validate_survey_data(sd, "Survey") == []


def test_empty_if_true_from_export_is_unset():
    data = {"units": [{"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
        {"type": "note", "name": "hello", "label": "hi"}]}},
        {"type": "SkipForward", "position": 20, "condition": "FALSE", "if_true": ""},
        {"type": "Endpage", "position": 30}]}
    assert not any("if_true" in e for e in validate_structure(data))
