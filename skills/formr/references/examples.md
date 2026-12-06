# Example Run Structures

These are working examples from the formr documentation. Use them as reference
for designing your own runs.

---

## 1. Basic Diary

A daily diary study with reminder emails and a loop.

```json
{
    "name": "BasicDiary",
    "units": [
        {
            "type": "Survey",
            "description": "demographics and contact info",
            "position": 10,
            "special": ""
        },
        {
            "type": "Pause",
            "description": "diary beginning: a pause until the diary is accessible",
            "position": 20,
            "special": "",
            "wait_until_time": "17:00:00",
            "body": "## Thank you for your participation\r\n\r\nWe will invite you to participate again tomorrow around 5pm."
        },
        {
            "type": "Email",
            "description": "diary invitation: sent after the pause above expires",
            "position": 30,
            "special": "",
            "account_id": 2,
            "subject": "Diary invitation",
            "recipient_field": "most recent reported address",
            "body": "Dear participant,\r\n\r\nplease fill out your diary now.\r\n\r\n{{login_link}}"
        },
        {
            "type": "Survey",
            "description": "diary: main diary survey (this one is repeated)",
            "position": 40,
            "special": ""
        },
        {
            "type": "SkipBackward",
            "description": "end of diary loop",
            "position": 50,
            "special": "",
            "condition": "nrow(diary) < 20",
            "if_true": 20
        },
        {
            "type": "Endpage",
            "description": "end of study",
            "position": 60,
            "special": "",
            "body": "## It's over\r\n\r\nThanks for participating."
        }
    ]
}
```

**Pattern**: Survey → Pause → Email → Survey → SkipBackward(→Pause) → Endpage.

---

## 2. Experience Sampling (ESM)

> These ESM examples send prompts by email. In a real ESM study, prompts go to the phone
> as push notifications from the installed run (PWA): add a `PushMessage` before each
> beep's Wait and keep the Email as the reminder. See `patterns/pwa-esm.md`.

Random-interval reminders throughout the day.

```json
{
    "name": "Experience_sampling",
    "units": [
        {
            "type": "Survey",
            "description": "get email, intro survey",
            "position": 10
        },
        {
            "type": "Pause",
            "description": "wait random time between 5-100min, only 9am-10pm",
            "position": 20,
            "relative_to": "library(lubridate)\r\nx_minutes = sample(5:100, 1)\r\nhour_now = hour(now())\r\ntime_passed(minutes = x_minutes) && hour_now > 9 && hour_now < 22",
            "body": "# Wait\r\nPlease wait for your first reminder."
        },
        {
            "type": "Email",
            "description": "reminder",
            "position": 30,
            "account_id": 1,
            "subject": "Time to tell us about your experiences!",
            "recipient_field": "most recent reported address",
            "body": "Time to tell us!\r\n\r\n{{login_link}}"
        },
        {
            "type": "Survey",
            "description": "experience sampling survey",
            "position": 40
        },
        {
            "type": "SkipBackward",
            "description": "loop the experience sampling",
            "position": 50,
            "condition": "nrow(experience_survey) < 100",
            "if_true": 30
        },
        {
            "type": "Endpage",
            "description": "end",
            "position": 60,
            "body": "kthxbye"
        }
    ]
}
```

**Key**: Uses `relative_to` with `lubridate` for random intervals, and `hour(now())` for time-of-day gating.

---

## 3. ESM with Wait Units and Reminder (Production Pattern)

> These ESM examples send prompts by email. In a real ESM study, prompts go to the phone
> as push notifications from the installed run (PWA): add a `PushMessage` before each
> beep's Wait and keep the Email as the reminder. See `patterns/pwa-esm.md`.

This is the production-tested pattern for experience sampling studies.
It uses Wait units for click-through windows, Email for cron-sent reminders,
SkipForward for time-gating, and SkipBackward for daily looping.

```json
{
    "name": "ESM_with_reminders",
    "units": [
        {
            "type": "Survey",
            "description": "baseline: collect contact info",
            "position": 10
        },
        {
            "type": "Pause",
            "description": "wait until next day 9AM before ESM starts",
            "position": 20,
            "wait_minutes": 600,
            "relative_to": "library(lubridate)\ntime_passed(hours = 1) && hour(now()) >= 9 && date(now()) > as.Date(baseline$created)",
            "body": "## See you tomorrow!\n\nThe ESM phase starts tomorrow at 9:00 AM."
        },
        {
            "type": "SkipForward",
            "description": "ESM beep 1: skip if past 12:00",
            "position": 25,
            "condition": "hour(now()) >= 12",
            "if_true": 50,
            "automatically_jump": 1,
            "automatically_go_on": 1
        },
        {
            "type": "Wait",
            "description": "ESM beep 1: wait up to 90 min for participant to click",
            "position": 30,
            "wait_minutes": 90,
            "body": 45
        },
        {
            "type": "Email",
            "description": "ESM beep 1: reminder email (cron only)",
            "position": 40,
            "account_id": 1,
            "subject": "Time to tell us about your experiences!",
            "recipient_field": "most recent reported address",
            "body": "Your morning questionnaire is ready!\n\n{{login_link}}",
            "cron_only": 1
        },
        {
            "type": "Survey",
            "description": "ESM survey",
            "position": 45
        },
        {
            "type": "SkipForward",
            "description": "ESM beep 2: skip if past 15:00",
            "position": 50,
            "condition": "hour(now()) >= 15",
            "if_true": 70,
            "automatically_jump": 1,
            "automatically_go_on": 1
        },
        {
            "type": "Wait",
            "description": "ESM beep 2: wait up to 90 min",
            "position": 55,
            "wait_minutes": 90,
            "body": 80
        },
        {
            "type": "Email",
            "description": "ESM beep 2: reminder (cron only)",
            "position": 60,
            "account_id": 1,
            "subject": "Afternoon questionnaire",
            "recipient_field": "most recent reported address",
            "body": "Time for your afternoon check-in!\n\n{{login_link}}",
            "cron_only": 1
        },
        {
            "type": "Survey",
            "description": "ESM survey",
            "position": 65
        },
        {
            "type": "Pause",
            "description": "overnight pause until next 9AM",
            "position": 70,
            "wait_minutes": 600,
            "relative_to": "library(lubridate)\ntime_passed(hours = 1) && hour(now()) >= 9",
            "body": "See you tomorrow!"
        },
        {
            "type": "Survey",
            "description": "ESM survey (afternoon, second instance)",
            "position": 75
        },
        {
            "type": "Pause",
            "description": "overnight pause (alternate path)",
            "position": 80,
            "wait_minutes": 600,
            "relative_to": "library(lubridate)\ntime_passed(hours = 1) && hour(now()) >= 9",
            "body": "See you tomorrow!"
        },
        {
            "type": "SkipForward",
            "description": "24hr dropout: if inactive for 24+ hours, end study",
            "position": 85,
            "condition": "nrow(esm) > 0 && as.numeric(difftime(now(), tail(esm$created, 1), units='hours')) > 24",
            "if_true": 110,
            "automatically_jump": 1,
            "automatically_go_on": 1
        },
        {
            "type": "SkipBackward",
            "description": "loop back to beep 1 if < 10 days and < 50 completions",
            "position": 90,
            "condition": "nrow(esm) < 50 && as.numeric(difftime(now(), baseline$created, units='days')) < 10.5",
            "if_true": 25
        },
        {
            "type": "Endpage",
            "description": "dropout: 24hr inactivity",
            "position": 110,
            "body": "We haven't heard from you in over 24 hours. Thank you for your participation so far."
        }
    ]
}
```

**Key patterns demonstrated:**
- **Wait `body` positions**: `body: 45` means "if participant clicks within 90 min, jump to position 45 (survey)"
- **SkipForward time gates**: skip entire beeps if the time window has passed
- **`cron_only: 1` on Email**: reminder emails are only sent by the cron daemon, not during participant visits
- **24-hour dropout**: SkipForward checks `difftime()` against last ESM completion
- **Loop condition**: SkipBackward checks both completion count and days elapsed since baseline

---

## 4. Filter / Screening

Skip participants who don't meet criteria.

```json
{
    "name": "Filter",
    "units": [
        {
            "type": "SkipForward",
            "description": "Filter condition, those with true can go on",
            "position": 10,
            "condition": "survey1$variable == 1",
            "automatically_jump": 1,
            "if_true": 30,
            "automatically_go_on": 1
        },
        {
            "type": "Endpage",
            "description": "Filtered people end here.",
            "position": 20,
            "title": "Filtered",
            "body": "You can't take part."
        }
    ]
}
```

**Pattern**: SkipForward (check condition → jump to 30) → Endpage (if condition false).

---

## 4. Reminder System

Send a reminder if participant hasn't responded within 60 minutes.

```json
{
    "name": "Reminder",
    "units": [
        {
            "type": "Wait",
            "description": "send a reminder if participant doesn't react within 60 minutes",
            "position": 10,
            "wait_minutes": 60,
            "body": 30
        },
        {
            "type": "Email",
            "description": "Reminder",
            "position": 20,
            "account_id": 2,
            "body": "Hey,\r\n\r\ndidn't you forget about your favourite study?\r\n{{login_link}}",
            "cron_only": 1
        }
    ]
}
```

**Key**: Wait's `body` = position to redirect on manual advance (30). Email's `cron_only=1` = only cron sends it.

---

## 5. Longitudinal Study

Wave-based design with 1-year gap.

```json
{
    "name": "Longitudinal_study",
    "units": [
        {
            "type": "Survey",
            "description": "wave1: initial survey, have to collect contact info here",
            "position": 110
        },
        {
            "type": "Pause",
            "description": "wait 1 year for wave 2",
            "position": 120,
            "wait_minutes": 525600,
            "body": "## Thank you\r\n\r\nWe'll recontact you in a year."
        },
        {
            "type": "Email",
            "description": "wave2: invitation",
            "position": 200,
            "account_id": 1,
            "subject": "Longitudinal study: Wave 2",
            "recipient_field": "most recent reported address",
            "body": "Remember us?\r\n\r\n{{login_link}}"
        },
        {
            "type": "Survey",
            "description": "wave2: survey",
            "position": 210
        },
        {
            "type": "Endpage",
            "description": "end",
            "position": 300,
            "body": "## Thank you\r\n\r\nYou could repeat 120-210 for more waves."
        }
    ],
    "settings": {
        "cron_active": 1,
        "footer_text": "Contact [study admin](mailto:email@example.com)"
    }
}
```

**Pattern**: Uses wide position gaps (110, 120, 200, 210, 300) to insert future waves.

---

## 6. Social Network Study

Complex multi-survey design with R calculations and dynamic item display.

The run has these units:
- Survey "friend_list" — asks how many friends, collects names/sex/type/size for up to 8 friends using `showif` conditions and inline choices
- Survey "friend_rate" — one friend at a time using `calculate` items to look up previous answers, inline R in labels, and `showif` on submit buttons to control flow
- SkipBackward — loops back to friend_rate until all friends rated
- Endpage — shows a DT datatable summary and ggplot

Key techniques demonstrated:
- `showif` with JavaScript-only (`//js_only`) for immediate client-side hide/show
- `calculate` items calling `nrow()`, `paste0()` for cross-survey lookups
- Inline R in labels: `` `r name` ``, `` `r his` ``
- Conditional submit buttons with different `showif` conditions

---

## 7. Inline Survey Data (JSON)

A run with surveys embedded directly in the structure via `survey_data`.
Each Survey unit defines its items inline as JSON objects.

```json
{
    "name": "RunWithInlineSurveys",
    "units": [
        {
            "type": "Survey",
            "description": "Consent and demographics",
            "position": 10,
            "special": "",
            "survey_data": {
                "name": "demographics",
                "items": [
                    {
                        "type": "note",
                        "name": "note_welcome",
                        "label": "<h1>Study Information</h1>",
                        "optional": 1,
                        "class": "label_align_center",
                        "showif": "",
                        "value": "",
                        "block_order": "",
                        "item_order": 1
                    },
                    {
                        "type": "mc_button",
                        "name": "consent",
                        "label": "Do you agree to participate?",
                        "optional": 0,
                        "class": "",
                        "showif": "",
                        "value": "",
                        "choice_list": null,
                        "type_options": null,
                        "block_order": "",
                        "item_order": 2,
                        "choices": {
                            "1": "Yes",
                            "2": "No"
                        }
                    },
                    {
                        "type": "number",
                        "name": "age",
                        "label": "Age in years",
                        "optional": 0,
                        "class": "",
                        "showif": "consent == 1",
                        "value": "",
                        "choice_list": null,
                        "type_options": "0,120,1",
                        "block_order": "",
                        "item_order": 3
                    },
                    {
                        "type": "submit",
                        "name": "page1",
                        "label": "Continue",
                        "optional": 0,
                        "class": "",
                        "showif": "",
                        "value": "",
                        "choice_list": null,
                        "type_options": null,
                        "block_order": "",
                        "item_order": 4
                    }
                ],
                "settings": {
                    "maximum_number_displayed": 0,
                    "displayed_percentage_maximum": 100,
                    "add_percentage_points": 1,
                    "enable_instant_validation": 0,
                    "expire_after": 0,
                    "google_file_id": null,
                    "unlinked": 0,
                    "expire_invitation_after": 0,
                    "expire_invitation_grace": 0,
                    "hide_results": 0
                }
            }
        },
        {
            "type": "Survey",
            "description": "Personality items with shared choice list",
            "position": 20,
            "special": "",
            "survey_data": {
                "name": "personality",
                "items": [
                    {
                        "type": "mc_heading",
                        "name": "head_likert",
                        "label": "",
                        "optional": 0,
                        "class": "mc_width80",
                        "showif": "",
                        "value": "",
                        "choice_list": null,
                        "type_options": null,
                        "block_order": "",
                        "item_order": 1,
                        "choices": {
                            "1": "Strongly disagree",
                            "2": "Disagree",
                            "3": "Neutral",
                            "4": "Agree",
                            "5": "Strongly agree"
                        }
                    },
                    {
                        "type": "mc",
                        "name": "extraversion",
                        "label": "I enjoy social gatherings.",
                        "optional": 0,
                        "class": "hide_label mc_width80",
                        "showif": "",
                        "value": "",
                        "choice_list": "head_likert",
                        "type_options": null,
                        "block_order": "",
                        "item_order": 2
                    },
                    {
                        "type": "mc",
                        "name": "neuroticism",
                        "label": "I worry about things often.",
                        "optional": 0,
                        "class": "hide_label mc_width80",
                        "showif": "",
                        "value": "",
                        "choice_list": "head_likert",
                        "type_options": null,
                        "block_order": "",
                        "item_order": 3
                    },
                    {
                        "type": "submit",
                        "name": "page2",
                        "label": "Submit",
                        "optional": 0,
                        "class": "",
                        "showif": "",
                        "value": "",
                        "choice_list": null,
                        "type_options": "auto",
                        "block_order": "",
                        "item_order": 4
}
                ],
                "settings": {
                    "maximum_number_displayed": 0,
                    "displayed_percentage_maximum": 100,
                    "add_percentage_points": 1,
                    "enable_instant_validation": 0,
                    "expire_after": 0,
                    "google_file_id": null,
                    "unlinked": 0,
                    "expire_invitation_after": 0,
                    "expire_invitation_grace": 0,
                    "hide_results": 0
                }
            }
        },
        {
            "type": "Endpage",
            "description": "end",
            "position": 30,
            "special": "",
            "body": "## Thank you"
        }
    ]
}
```

**Key techniques demonstrated:**
- `survey_data` embedding items as JSON objects with all fields
- `choices` as key-value objects (string → string)
- Shared choice list via `choice_list` referencing a `mc_heading` item's choices
- `type_options` as separate field (e.g. `"0,120,1"`, `"auto"`)
- Survey settings object controlling progress bar and validation
- Multiple Survey units in one run, each with independent survey_data
