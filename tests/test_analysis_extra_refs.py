"""Reference checker: R names defined by the code itself are not surveys."""
from formr_mcp.analysis import analyze_structure


def _missing(units):
    return [f["message"] for f in analyze_structure({"units": units})
            if "no survey unit with that name" in f["message"]]


SURVEY = {"type": "Survey", "position": 10, "survey_data": {"name": "diary", "items": [
    {"type": "number", "name": "mood", "label": "Mood", "type_options": "1,5,1"},
    {"type": "submit", "name": "go", "label": "Go"}]}}


def test_local_from_an_earlier_chunk_of_the_same_page():
    body = ("```{r setup, include=FALSE}\nknitr::opts_chunk$set(echo = FALSE)\n"
            "d <- diary\n```\n\nMean: `r mean(d$mood)`\n\n```{r}\nplot(d$mood)\n```")
    assert _missing([SURVEY, {"type": "Endpage", "position": 20, "body": body}]) == []


def test_function_parameters_and_loop_variables():
    body = ("```{r}\nf <- function(x, df = NULL) x$mood\nfor (row in list(diary)) print(row$mood)\n```")
    assert _missing([SURVEY, {"type": "Endpage", "position": 20, "body": body}]) == []


def test_a_real_typo_is_still_reported():
    assert _missing([SURVEY, {"type": "Endpage", "position": 20, "body": "`r mean(diarry$mood)`"}])
