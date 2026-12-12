import re

KNOWN_TYPES = {
    "Survey", "Page", "Email",
    "Branch", "SkipForward", "SkipBackward",
    "External", "Pause", "Wait",
    "Shuffle", "PushMessage", "Privacy", "Endpage",
}

BRANCH_TYPES = {"Branch", "SkipForward", "SkipBackward"}

# Item names (Item::validate, SpreadsheetReader), as tested on the engine: an invalid name
# fails the whole import, and a name that clashes with a results-table column (MySQL compares
# column names case-insensitively) or is longer than 64 characters (MySQL's identifier limit)
# leaves the survey without a results table while the upload reports success. `id` is not a
# column of the results table, so formr accepts it in any case.
ITEM_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,63}$")
RESERVED_ITEM_NAMES = {"session_id", "study_id", "iteration", "created", "modified", "ended", "expired"}

# Items that MUST define choices (mirrors PHP $hasChoices = true, no auto-generation)
CHOICES_REQUIRED = {
    "mc", "mc_button", "mc_multiple", "mc_multiple_button", "mc_heading",
    "choose_two_weekdays",
    "select_one", "select_multiple", "select_or_add_one",
    "range",
    "add_to_home_screen", "push_notification", "request_cookie",
}

# Items that MUST NOT have choices (mirrors PHP $hasChoices = false)
CHOICES_FORBIDDEN = {
    "check", "check_button",
    "submit", "note", "note_iframe", "block",
    "text", "textarea", "number", "letters", "email", "url", "tel", "cc", "blank",
    "date", "datetime", "datetime-local", "time", "month", "week", "year", "yearmonth",
    "color", "geopoint",
    "file", "image", "audio", "video",
    "calculate", "hidden", "get", "server", "browser", "ip", "referrer", "random",
    "request_phone", "timezone",
}

# Items where choices are allowed but not required are not explicitly
# listed — they pass through validation without error in either case.
# This includes: select_or_add_multiple, sex, and range_ticks / rating_button, which
# generate their choices from type_options (RangeTicks.php, RatingButton.php setMoreOptions).

KNOWN_ITEM_TYPES = {
    "note", "note_iframe", "block", "submit",
    "text", "textarea", "number", "letters", "email", "url", "tel", "cc", "blank",
    "date", "datetime", "datetime-local", "time", "month", "week", "year", "yearmonth",
    "mc", "mc_button", "mc_multiple", "mc_multiple_button", "mc_heading",
    "check", "check_button", "choose_two_weekdays",
    "select_one", "select_multiple", "select_or_add_one", "select_or_add_multiple",
    "timezone",
    "range", "range_ticks", "rating_button", "sex",
    "calculate", "hidden", "get", "server", "browser", "ip", "referrer", "random",
    "file", "image", "audio", "video",
    "geopoint", "color",
    "request_phone", "add_to_home_screen", "push_notification", "request_cookie",
}


UNIT_SCHEMAS: dict[str, dict[str, list[str] | str]] = {
    "Survey": {
        "required": ["type", "position"],
        "optional": ["description", "special", "study_id", "survey_data"],
        "description": "A survey/questionnaire presented to the participant.",
    },
    # Page and Endpage are the same unit type in formr (class Page, type 'Endpage').
    # When you create a 'Page' unit, formr normalizes its type to 'Endpage' on upload.
    # Downloaded structures will always show type='Endpage'. Both are accepted here.
    "Page": {
        "required": ["type", "position"],
        "optional": ["description", "special", "body"],
        "description": "A markdown page with optional R knitr rendering. NOTE: formr normalizes Page→Endpage on upload.",
    },
    "Email": {
        "required": ["type", "position"],
        "optional": ["description", "special", "subject", "account_id", "recipient_field", "body", "cron_only"],
        "description": "Sends an email to the participant.",
    },
    "Branch": {
        "required": ["type", "position", "condition", "if_true"],
        "optional": ["description", "special", "automatically_jump", "automatically_go_on"],
        "description": "Branching unit: if condition is true, jump to if_true position.",
    },
    "SkipForward": {
        "required": ["type", "position", "condition", "if_true"],
        "optional": ["description", "special", "automatically_jump", "automatically_go_on"],
        "description": "Skip forward unit: if condition is true, skip to if_true position.",
    },
    "SkipBackward": {
        "required": ["type", "position", "condition", "if_true"],
        "optional": ["description", "special"],
        "description": "Skip backward unit: allows looping back to earlier position.",
    },
    "External": {
        "required": ["type", "position"],
        "optional": ["description", "special", "address", "api_end", "expire_after"],
        "description": "External redirect or R expression evaluation.",
    },
    "Pause": {
        "required": ["type", "position"],
        "optional": ["description", "special", "wait_until_time", "wait_until_date", "wait_minutes", "relative_to", "body"],
        "description": "Pauses the run for a set duration or until a date/time.",
    },
    "Wait": {
        "required": ["type", "position"],
        "optional": ["description", "special", "wait_until_time", "wait_until_date", "wait_minutes", "relative_to", "body"],
        "description": "Wait unit (extends Pause). Body stores the advance-on-click position.",
    },
    "Shuffle": {
        "required": ["type", "position"],
        "optional": ["description", "special", "groups"],
        "description": "Randomly shuffles participants into groups.",
    },
    "PushMessage": {
        "required": ["type", "position"],
        "optional": ["description", "special", "message", "topic", "priority", "time_to_live", "badge_count", "vibrate", "require_interaction", "renotify", "silent"],
        "description": "Sends a push notification.",
    },
    "Privacy": {
        "required": ["type", "position"],
        "optional": ["description", "special", "privacy_label", "tos_label"],
        "description": "Privacy consent and terms of service checkboxes.",
    },
    "Endpage": {
        "required": ["type", "position"],
        "optional": ["description", "special", "body"],
        "description": "End page displayed at the conclusion of a run. Permanently ends the run session.",
    },
}


def get_unit_type_schemas() -> dict:
    return dict(UNIT_SCHEMAS)


def undefined_choice_lists(items: list) -> dict[str, list[str]]:
    """Choice lists that items name but no item of the survey defines (an item defines the
    list named by its choice_list, or by its own name without one, when it carries choices:
    the upload sets choice_list to the name then). formr rejects the whole survey:
    "Choice list X does not exist", and the upload still reports success."""
    defined = {i.get("choice_list") or i.get("name") for i in items
               if isinstance(i, dict) and i.get("choices")}
    missing: dict[str, list[str]] = {}
    for i in items:
        if not isinstance(i, dict):
            continue
        cl = i.get("choice_list")
        if isinstance(cl, str) and cl and not i.get("choices") and cl not in defined:
            missing.setdefault(cl, []).append(str(i.get("name") or "?"))
    return missing


def validate_survey_data(survey_data: object, unit_label: str) -> list[str]:
    errors = []

    if not isinstance(survey_data, dict):
        errors.append(f"{unit_label}: 'survey_data' must be a JSON object")
        return errors

    name = survey_data.get("name")
    if not isinstance(name, str) or not name:
        errors.append(f"{unit_label}: 'survey_data.name' is required and must be a non-empty string")

    items = survey_data.get("items")
    if not isinstance(items, list):
        errors.append(f"{unit_label}: 'survey_data.items' is required and must be an array")
        return errors

    if len(items) == 0:
        errors.append(f"{unit_label}: 'survey_data.items' must have at least one item")

    seen_names: dict[str, int] = {}
    for j, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{unit_label}: item at index {j} must be a JSON object")
            continue

        item_type = item.get("type")
        if not isinstance(item_type, str) or not item_type:
            errors.append(f"{unit_label}: item at index {j} is missing 'type'")
        elif item_type not in KNOWN_ITEM_TYPES:
            errors.append(
                f"{unit_label}: item at index {j}: unknown item type '{item_type}'"
            )

        item_name = item.get("name")
        if not isinstance(item_name, str) or not item_name:
            errors.append(f"{unit_label}: item at index {j} is missing 'name'")
        elif not ITEM_NAME_RE.match(item_name):
            errors.append(
                f"{unit_label}: item '{item_name}': invalid name. formr needs 2-64 characters: "
                f"a letter first, then letters, digits or underscores (no spaces, dots, dashes)"
            )
        elif item_name.lower() in RESERVED_ITEM_NAMES:
            errors.append(
                f"{unit_label}: item '{item_name}': name is reserved by formr "
                f"({', '.join(sorted(RESERVED_ITEM_NAMES))})"
            )
        elif item_name.lower() in seen_names:
            errors.append(
                f"{unit_label}: item '{item_name}': duplicate name (already item at index "
                f"{seen_names[item_name.lower()]}; formr compares names case-insensitively)"
            )
        else:
            seen_names[item_name.lower()] = j

        if isinstance(item.get("choices"), list):
            # formr stores a list with keys 0, 1, ...: the answers' values are 0-based numbers
            # (not the labels), and a range slider shows choices[1] on the left (probed v1.16.1).
            errors.append(
                f"{unit_label}: item '{item_name or j}': write 'choices' as an object of value: "
                f"label, e.g. {{\"1\": \"first\", \"2\": \"second\"}} (range/rating_button: "
                f"\"1\" = left label, \"2\" = right label). formr stores a list with the values 0, 1, ..."
            )

        optional = item.get("optional")
        if optional is not None and (not isinstance(optional, int) or optional not in (0, 1)):
            errors.append(
                f"{unit_label}: item '{item_name or j}': 'optional' must be 0 or 1, "
                f"got {type(optional).__name__}"
            )

        item_order = item.get("item_order")
        if item_order is not None and (not isinstance(item_order, int) or isinstance(item_order, bool)):
            errors.append(
                f"{unit_label}: item '{item_name or j}': 'item_order' must be an integer"
            )

        choice_list = item.get("choice_list")
        choices = item.get("choices")
        has_choices = bool(choices) or bool(choice_list)

        if choices is not None and not isinstance(choices, (dict, list)):
            errors.append(
                f"{unit_label}: item '{item_name or j}': 'choices' must be an object or array"
            )

        if item_type in CHOICES_REQUIRED and not has_choices:
            errors.append(
                f"{unit_label}: item '{item_name or j}' (type '{item_type}'): "
                f"requires 'choices' or 'choice_list' — this item type must have choices defined"
            )
        elif item_type in CHOICES_FORBIDDEN and choices:
            errors.append(
                f"{unit_label}: item '{item_name or j}' (type '{item_type}'): "
                f"must not have 'choices' — this item type does not support choices"
            )

        type_options = item.get("type_options")
        if type_options is not None and not isinstance(type_options, (str, dict, type(None))):
            errors.append(
                f"{unit_label}: item '{item_name or j}': 'type_options' must be a string, object, or null"
            )

    for cl, users in undefined_choice_lists(items).items():
        errors.append(
            f"{unit_label}: choice_list '{cl}' (used by {', '.join(users)}) is not defined: give "
            f"one item of this survey 'choice_list': '{cl}' and its 'choices', or inline 'choices' "
            f"on each item. formr rejects the whole survey otherwise"
        )

    settings = survey_data.get("settings")
    if settings is not None and not isinstance(settings, dict):
        errors.append(f"{unit_label}: 'survey_data.settings' must be a JSON object")

    if isinstance(settings, dict):
        use_paging = settings.get("use_paging")
        if use_paging is not None and use_paging != 0:
            errors.append(
                f"{unit_label}: 'use_paging' must be 0 or omitted. "
                f"Custom Paging is legacy and unsupported — "
                f"use 'submit' items in the item list to create page breaks."
            )
        if "page_items" in settings:
            errors.append(
                f"{unit_label}: 'page_items' is not supported. "
                f"Use 'submit' items in the item list to create page breaks."
            )

    return errors


def validate_structure(data: dict) -> list[str]:
    errors = []

    if not isinstance(data, dict):
        return ["Structure must be a JSON object"]

    if "units" not in data:
        return ["Structure must contain a 'units' array"]
    if not isinstance(data["units"], list):
        return ["'units' must be an array"]

    units = data["units"]
    positions = {}

    for i, unit in enumerate(units):
        if not isinstance(unit, dict):
            errors.append(f"Unit at index {i} must be a JSON object")
            continue

        unit_type = unit.get("type")
        if not isinstance(unit_type, str) or not unit_type:
            errors.append(f"Unit at index {i} is missing 'type'")
            continue

        if unit_type not in KNOWN_TYPES:
            known = ", ".join(sorted(KNOWN_TYPES))
            errors.append(
                f"Unit '{unit_type}' at index {i}: unknown type. "
                f"Valid types: {known}"
            )
            continue

        if "position" not in unit:
            errors.append(f"Unit '{unit_type}' at index {i} is missing 'position'")
            continue

        pos = unit["position"]
        if not isinstance(pos, int) or isinstance(pos, bool):
            errors.append(
                f"Unit '{unit_type}' at index {i}: 'position' must be an integer, got {type(pos).__name__}"
            )
            continue

        if pos in positions:
            errors.append(
                f"Duplicate position {pos}: '{unit_type}' at index {i} "
                f"and '{positions[pos]}' at index {positions[f'_{pos}']}"
            )
        else:
            positions[pos] = unit_type
            positions[f"_{pos}"] = i

        if unit_type in BRANCH_TYPES:
            if_true = unit.get("if_true")
            # formr's own export writes "" for an unset if_true
            if if_true not in (None, "") and (
                not isinstance(if_true, int) or isinstance(if_true, bool)
            ):
                errors.append(
                    f"Branch unit '{unit_type}' at position {pos}: "
                    f"'if_true' must be an integer, got {type(if_true).__name__}"
                )

        if unit_type == "Survey" and "survey_data" in unit:
            survey_errors = validate_survey_data(
                unit["survey_data"],
                f"Survey unit at position {pos}",
            )
            errors.extend(survey_errors)

    for i, unit in enumerate(units):
        if not isinstance(unit, dict):
            continue
        pos = unit.get("position")
        unit_type = unit.get("type", "?")
        if not isinstance(pos, int):
            continue
        if unit_type in BRANCH_TYPES:
            if_true = unit.get("if_true")
            if isinstance(if_true, int) and if_true not in positions:
                errors.append(
                    f"Branch unit '{unit_type}' at position {pos}: "
                    f"'if_true'={if_true} does not match any unit position"
                )

    if positions:
        first_pos = min(p for p in positions if isinstance(p, int))
        first_type = positions[first_pos]
        if first_type in ("Page", "Endpage"):
            errors.append(
                f"The run starts with a '{first_type}' at position {first_pos} — "
                f"Page and Endpage units must follow a content unit (e.g. Survey), "
                f"not lead the run. Use a Survey or Privacy unit as the entry point."
            )

    return errors


def missing_after_upload(sent: dict, received: dict) -> list[str]:
    """Surveys whose items formr did not create. formr imports the units even when a
    survey's items fail its checks, and reports success; the survey is then left empty
    (no results table). Compare what was sent with the structure formr returns."""
    def surveys(structure: dict) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for unit in structure.get("units") or []:
            sd = unit.get("survey_data") if isinstance(unit, dict) else None
            if isinstance(sd, dict) and sd.get("name"):
                out[sd["name"]] = {i.get("name") for i in sd.get("items") or []
                                   if isinstance(i, dict) and i.get("name")}
        return out

    got = surveys(received)
    problems = []
    for name, items in surveys(sent).items():
        if name not in got:
            problems.append(f"survey '{name}' is missing from the run")
            continue
        lost = sorted(items - got[name])
        if lost and not got[name]:
            problems.append(f"survey '{name}' has no items: formr rejected it")
        elif lost:
            problems.append(f"survey '{name}' lost items: {', '.join(lost)}")
    return problems


# Survey settings PATCH /v1/surveys/{name} accepts (formr Api/V1/SurveyResource.php).
SURVEY_SETTINGS = ("expire_after", "expire_invitation_after", "expire_invitation_grace",
                   "maximum_number_displayed", "displayed_percentage_maximum", "add_percentage_points",
                   "enable_instant_validation", "unlinked", "hide_results", "use_paging")


def _setting(value):
    if value is None or value == "":
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return str(value)


def settings_not_applied(sent: dict, received: dict) -> dict[str, dict]:
    """Survey settings in the uploaded structure that formr did not store. A structure
    import applies a survey's settings only when it creates the survey; for one that
    exists it updates the items and keeps the old settings (SurveyStudy.php, v1.16.1)."""
    def surveys(structure: dict) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for unit in structure.get("units") or []:
            sd = unit.get("survey_data") if isinstance(unit, dict) else None
            if isinstance(sd, dict) and sd.get("name"):
                out[sd["name"]] = sd.get("settings") or {}
        return out

    got = surveys(received)
    diff: dict[str, dict] = {}
    for name, settings in surveys(sent).items():
        stored = got.get(name)
        if stored is None:
            continue
        wrong = {k: v for k, v in settings.items()
                 if k in SURVEY_SETTINGS and _setting(v) != _setting(stored.get(k))}
        if wrong:
            diff[name] = wrong
    return diff


async def apply_survey_settings(client, sent: dict, received: dict) -> list[str]:
    """Set the survey settings an upload left at their old values; returns what is still
    not applied, with formr's reason."""
    from formr_mcp.client import FormrClientError

    left = []
    for survey, settings in settings_not_applied(sent, received).items():
        try:
            await client.patch_survey(survey, settings)
        except FormrClientError as e:
            reason = ("the API client lacks the survey:write scope" if e.status == 403 else str(e))
            shown = ", ".join(f"{k}={v}" for k, v in settings.items())
            left.append(f"survey '{survey}': {shown} not applied ({reason})")
    return left
