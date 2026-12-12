# Runs: units, flow, timing

How a run executes: units, positions, branching, Wait/Pause timing, External units, ESM designs, settings.

## Run Concepts

### What is a run?

A **run** is an ordered composition of **units** that participants traverse.
Think of it as a study timeline. Units execute sequentially by `position`.
The participant moves from one position to the next unless a branch redirects them.

### Key rules

- **Units are ordered by `position`** — an integer field. Lower positions execute first.
- **Sequential flow by default** — when a unit completes, the participant moves to the next higher position.

> **⚠️ CRITICAL: Page and Endpage units permanently end the run session.**
> `Page` and `Endpage` set `end_session = true` and `end_run_session = true`.
> This means the participant **cannot advance past them** — there is no "continue"
> button. **Every unit after a Page/Endpage that isn't reached via a branch
> is unreachable.** If you need a Pause that participants can wait at and then
> continue, use `Pause` (not `Page`). If you need informational text followed by
> more units, put it in a `Survey` note item or a `Pause` body — never a `Page`.

> **Note on Page vs Endpage:** `Page` and `Endpage` are the same unit type in formr.
> The PHP class is `Page` but the stored type is `'Endpage'`. When you create a `Page`
> unit and upload it, formr normalizes the type to `Endpage`. Downloaded structures
> will always show `type='Endpage'`. Use `Endpage` in your run structures — it's the
> canonical name. `Page` is accepted as an alias.

- **Branches redirect** — `Branch`, `SkipForward`, and `SkipBackward` use an R `condition` expression.
  If `TRUE`, the participant jumps to the `if_true` position.
- **Surveys collect data** — a `Survey` unit links to a survey definition (either existing `study_id` or inline `survey_data`).
- **Emails are sent automatically** — `Email` units fire when reached (or on cron for `cron_only=1`).
- **Pauses wait** — `Pause` units stall progress until a time, date, or duration passes. No user interaction; the page displays the `body` content.
- **Waits are interactive pauses** — `Wait` units stall progress only while the participant is away. Any participant request that reaches or opens the Wait before it elapses jumps to the position stored in `body`; when it elapses (background queue), the run continues at the next position. There is no button: opening the run link is the "click". See *How Wait.body works*.
- **External units execute R or redirect** — `External` units either redirect to a URL, or **execute full R code** (via OpenCPU) when the `address` field doesn't start with `http`. This enables SMS gateway calls, phone number transformation, and other dynamic logic.

### Position spacing

Use spaced positions (10, 20, 30...) so you can insert units between existing ones later.
Positions are integers. Duplicate positions are not allowed.

### Unit flow diagram

```
position 10: Survey "demographics"
    ↓ (auto-advance after submit)
position 20: SkipForward "age check"
    ├─ condition: age < 18 → if_true: 40 (skip to end)
    ↓ (condition FALSE)
position 30: Survey "main study"
    ↓
position 40: Endpage "thank you"
```

### Wait units — the key to ESM/diary designs

`Wait` extends `Pause` with **interactive advancement**: a participant who opens the run
link before the timer expires jumps ahead. This is essential for experience sampling and diary studies
where participants should be able to start a survey when they receive a notification.

#### How Wait.body works

The `body` field on a `Wait` unit is **not** display content — it is the **integer position**
the participant jumps to. Which way the Wait goes depends on *who* executes it (tested on
formr v1.15, run-semantics R-WAIT-1/2):

```
Wait (body: survey_position, wait_minutes: 90)
  → any participant request before 90 min (opening the link, or the same request that
    completed the unit before the Wait)              → jumps to survey_position at once
  → reached or re-checked by the background queue   → holds (participant sees nothing)
  → 90 min pass (queue)                             → next position (e.g. reminder)
```

Consequences:

- A Wait **directly after a Survey** never holds: the participant who submits the survey
  reaches it in the same request and jumps to `body` immediately. To hold, put a Pause
  before it (as in the ESM beep below), so the queue, not the participant, reaches it.
- `analyze_run` warns about a Wait that directly follows a Survey.
- The scenario step `advance` / `skip_wait` on a Wait goes to the **next** position (as if
  the timer expired), not to `body`; `visit` or `execute` takes the `body` path.

#### ESM beep pattern

ESM prompts go to the phone as push notifications: the run is installed as a web app
(PWA) during onboarding and each beep is a `PushMessage` before the Wait, with the
Email as the reminder for a missed push. Full design, onboarding items and the one
manual admin step: `patterns/pwa-esm.md`. Do not tell users formr has no app or no
notifications.

The beep itself uses SkipForward + (PushMessage) + Wait + Email + Survey:

```
position 10: SkipForward (if hour >= 12 → jump to beep 2)
position 20: Wait (body: 60, wait_minutes: 90) — advance to survey on click
position 30: Email (cron_only: 1) — reminder, only sent by cron
position 40: Survey "esm"
position 50: SkipBackward or continue to next beep
```

- **SkipForward** skips the beep if the time window has passed (e.g., `hour(now()) >= 12`)
- **Wait** sends a participant who opens the link (e.g. from the push) to the survey within the time window; the SkipForward/Pause before it ensures the queue, not the participant, reaches it
- **Email** (with `cron_only: 1`) sends the reminder only via cron, not on participant visit
- After the ESM survey, logic loops back or advances to the next beep

### Pause/Wait timing with relative_to

The `relative_to` field on Pause/Wait units is an **R expression** that determines
the base timestamp. The unit expires at `base_timestamp + wait_minutes`.

- If `relative_to` is empty and `wait_minutes` is set, the default is
  `tail(survey_unit_sessions$created, 1)` — the timestamp of the most recent unit session.
- If `relative_to` returns a **POSIXct timestamp**, the pause expires at
  `timestamp + wait_minutes * 60`.
- If `relative_to` returns **TRUE**, the pause expires immediately.
- If `relative_to` returns **FALSE**, the pause never expires (waits indefinitely).
- `wait_until_time` and `wait_until_date` are additional constraints — the pause
  won't expire until the specified time-of-day and/or date are also met.

#### Common relative_to expressions

```r
# Wait until next day 9 AM:
time_passed(hours = 12) && hour(now()) >= 9

# Wait until 9 AM on the day after the baseline survey:
library(lubridate)
time_passed(hours = 1) && hour(now()) >= 9 &&
  date(now()) > as.Date(baseline$created)

# Pause for 3 hours from when SMS was sent:
tail(survey_unit_sessions$created, 1)

# Check if it's within a time window (for SkipForward conditions):
hour(now()) >= 9 && hour(now()) < 12
```

### System variables available in R expressions

#### survey_unit_sessions

A data frame tracking every unit visit for the **current participant**. Key columns:

> **SCOPE**: Contains ONLY the current participant's rows. To access data across
> ALL participants, use the formr V1 API anywhere in run R code (see §10 below).

| Column | Type | Description |
|--------|------|-------------|
| `id` | int | Unit session ID |
| `unit_id` | int | Which unit definition |
| `run_session_id` | int | Which participant run session |
| `created` | datetime | When this unit session was created |
| `ended` | datetime | When ended (NULL = still active) |
| `result` | varchar | Human-readable result (e.g., 'survey_started', 'pause_ended') |

Common patterns:
```r
# When was the SMS last sent? (position of the External unit)
tail(survey_unit_sessions[survey_unit_sessions$position == 55, ]$created, 1)

# Has the participant visited any ESM survey yet?
nrow(esm) > 0

# How long since last ESM completion?
as.numeric(difftime(now(), tail(esm$created, 1), units = "hours")) > 24
```

#### survey_run_sessions

| Column | Type | Description |
|--------|------|-------------|
| `session` | varchar(64) | Unique session code (the participant's login code) |
| `created` | datetime | When the run session was created |
| `ended` | datetime | When ended (NULL = still active) |
| `position` | smallint | Current position in the run |

Use `survey_run_sessions$session` to construct personalized links for other runs
(e.g., acquaintance surveys).

#### .formr special variables

These are available in R code evaluated by OpenCPU:
- `.formr$login_link` — the participant's personal link (a URL, not an `<a>` tag)
- `.formr$login_code` — the participant's session code (= their login link code)
- `.formr$last_action_time` — timestamp of the participant's last action
- `.formr$nr_of_participants` — total number of participants in the run
- `.formr$secret_<name>` — run secrets (only injected if referenced in code)

#### Placeholders: `{{login_link}}` and friends

`{{login_link}}`, `{{login_url}}`, `{{login_code}}`, `{{settings_link}}`, `{{settings_url}}`,
`{{logout_link}}`, `{{logout_url}}` are filled **only** in Email units (subject and body),
External units (the address) and Page/Endpage bodies. In an External whose address is R
code, only the address R returns is filled: a placeholder that R uses itself (in an SMS
text it sends, a URL it calls) is an opaque token there; use `.formr$login_link` in R. Anywhere else (a Pause body, a survey
item's label) the participant sees `{{login_link}}` as written. There, use R:
``[your personal link](`r .formr$login_link`)`` or `` `r .formr$login_code` ``
(tested on formr v1.16.1). `analyze_run` warns about placeholders where they aren't filled.

### Common patterns

#### Filter (SkipForward)
SkipForward at position 10 checks a condition. If TRUE, jump to position 30 (main study).
If FALSE, fall through to position 20 (end page).

#### Diary loop (SkipBackward)
After the diary survey at position 40, a SkipBackward at 50 checks if enough entries exist.
If not enough, jump back to position 20 (pause until next reminder).

#### Longitudinal study
Survey (wave 1) → Pause (1 year) → Email (invitation) → Survey (wave 2) → Endpage.

#### Reminder system (Wait + Email)
```
Wait (body: 30, wait_minutes: 60)
  → participant opens the link → jumps to position 30 (survey)
  → 60 min timer expires → advances to position 20 (email)
Email (cron_only: 1)  → sends reminder only via cron
```
The Wait's `body = 30` means "if the participant arrives, redirect them to position 30."
The Email's `cron_only = 1` means "only send this via cron, not when the participant visits."

#### 24-hour dropout detection
```r
# In a SkipForward condition — skip to exclusion if inactive for 24+ hours
nrow(esm) > 0 && as.numeric(difftime(now(), tail(esm$created, 1), units = "hours")) > 24
```

#### Reminder deduplication
```r
# In a SkipForward condition — skip reminder if one was already sent today
length(survey_unit_sessions[survey_unit_sessions$position == 60, ]$created) > 0 &&
  date(tail(survey_unit_sessions[survey_unit_sessions$position == 60, ]$created, 1)) == today()
```

### Settings

Use `update_run_settings(name, settings)` to change a run's settings.
Pass only the fields you want to change. Available settings:

| Field | Type | Description |
|-------|------|-------------|
| `title` | string | Study display title |
| `description` | string | Markdown study description |
| `footer_text` | string | Markdown footer text |
| `public_blurb` | string | Text shown on public run listing |
| `privacy` | string | Markdown privacy policy |
| `tos` | string | Markdown terms of service |
| `header_image_path` | string | Path to header image |
| `custom_css` | string | Custom CSS content (written to file) |
| `custom_js` | string | Custom JavaScript content (written to file) |
| `custom_r` | string | Custom R functions (written to file) |
| `cron_active` | 0/1 | Whether cron daemon processes this run |
| `use_material_design` | 0/1 | **Forbidden** — must be 0 or omitted. Legacy theme, use custom_css instead. |
| `expiresOn` | string | Run expiry date (YYYY-MM-DD, must be future) |
| `expire_cookie_value` | int | Cookie lifetime value (combined with unit) |
| `expire_cookie_unit` | string | Cookie lifetime unit: seconds, minutes, hours, days, months, years |
| `public` | int | Visibility: 0=admin/test-users only, 2=accessible with link; 1 and 3 are rarely used |
| `locked` | 0/1 | Lock run to prevent modifications |

#### Clearing settings

When clearing a run setting field (e.g. `header_image_path`), passing `null` via
`update_run_settings` may be silently ignored by the formr API. Use an empty
string `""` instead:

```
# Does NOT clear the field:
update_run_settings(name, {"header_image_path": null})

# Correctly clears the field:
update_run_settings(name, {"header_image_path": ""})
```

## Advanced Unit Types: Wait, External, Secrets, and ESM

These unit types and patterns are essential for diary and experience sampling
studies.

### Wait Unit

The `Wait` unit extends `Pause` with **interactive click-through**. It is the
key building block for ESM/diary study designs.

#### How it works

When a participant arrives at a Wait unit:
1. If the **participant's request** executes it (they open the link, or their own request
   reaches it), they jump to the position stored in `body`
2. If the **timer expires** (cron processes the unit), they advance to the next
   sequential position

This creates two paths:
- **Participant arrives** → Wait → jumps to `body` position at once (usually a survey)
- **Timer expires** (cron) → Wait → advance to next position (usually a reminder Email)

#### Fields

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | `"Wait"` |
| `position` | int | Position in the run |
| `description` | string | Description |
| `body` | **int** | The position a participant request jumps to before the Wait elapses. **NOT display content.** |
| `wait_minutes` | decimal | Minutes to wait before advancing via cron |
| `wait_until_time` | string | Time of day HH:MM:SS for additional time gate |
| `wait_until_date` | string | Date for additional date gate |
| `relative_to` | string | R expression for dynamic timing (same as Pause) |

#### Example: ESM beep with 90-min window

```json
{
    "type": "Wait",
    "position": 30,
    "description": "ESM beep: wait up to 90 min for participant",
    "wait_minutes": 90,
    "body": 45,
    "relative_to": ""
}
```

- Participant opens the link within 90 min → jumps to position 45 (ESM survey)
- 90 min passes (cron) → advances to position 31 (reminder Email)

#### Critical: Wait body is a position, NOT content

The `body` field on a Wait unit is the **integer position** a participant is
redirected to. Do NOT put HTML or markdown in it — that's what Pause `body` is for.
If you write `"body": "<p>Click here</p>"`, formr will try to parse it as a
position number and fail.

### External Unit — R Code Execution

When the `address` (JSON field name: `address`, originally `external_link`)
doesn't start with `http`, formr treats it as **R code** and evaluates it
via OpenCPU with the participant's full run data available.

#### What External R code can do

- Send SMS messages via API (`httr::GET()` / `httr::POST()`)
- Transform data (e.g., phone number formatting)
- Return a URL string → participant is redirected to that URL
- Return `FALSE` → no redirect, advance to next unit
- Access all survey data for the current participant

#### Fields

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | `"External"` |
| `position` | int | Position in the run |
| `description` | string | Description |
| `address` | string | URL for redirect, or R code for execution |
| `api_end` | 0 or 1 | `0` = auto-advance after execution (default). `1` = wait for external callback |
| `expire_after` | int | Minutes until unit auto-expires (with `api_end=1`) |

#### Example: Send SMS via API

```json
{
    "type": "External",
    "position": 80,
    "description": "Send SMS notification",
    "address": "library(stringr)\nphone <- str_replace_all(baseline$phone, \" \", \"\")\nhttr::GET(paste0(\"https://sms.example.com/send?to=\", phone, \"&msg=Hello\"))\nFALSE",
    "api_end": 0,
    "expire_after": 0
}
```

#### Secrets for API credentials

Never hardcode API keys. Store them in run secrets and reference via
`.formr$secret_<name>`:

```r
# In External unit address:
sms_key <- .formr$secret_sms_key
httr::GET(paste0("https://sms.example.com/send?key=", sms_key, "&to=", phone))
```

To add secrets, include them in the run settings:
```json
{"secrets": ["sms_key", "sms_password"]}
```
Then fill in actual values via the formr admin interface.

### ESM Study Design Pattern

The production-tested ESM pattern uses these units for each daily beep:

```
SkipForward (time gate) → PushMessage (beep) → Wait (click window) → Email (reminder) → Survey
```

The examples below show the email-only variant (no PushMessage); with the PWA, put a
`PushMessage` right before each Wait (`patterns/pwa-esm.md`).

#### Complete beep structure

```json
{
    "type": "SkipForward",
    "position": 25,
    "condition": "hour(now()) >= 12",
    "if_true": 50,
    "description": "Skip beep 1 if past 12:00"
}
{
    "type": "Wait",
    "position": 30,
    "wait_minutes": 90,
    "body": 45,
    "description": "90-min click window for beep 1"
}
{
    "type": "Email",
    "position": 40,
    "cron_only": 1,
    "subject": "Time for your questionnaire!",
    "body": "{{login_link}}"
}
{
    "type": "Survey",
    "position": 45,
    "description": "ESM survey"
}
```

#### 24-hour dropout detection

```json
{
    "type": "SkipForward",
    "position": 85,
    "condition": "nrow(esm) > 0 && as.numeric(difftime(now(), tail(esm$created, 1), units='hours')) > 24",
    "if_true": 110,
    "description": "24hr inactivity → end study"
}
```

#### Reminder deduplication

```json
{
    "type": "SkipForward",
    "position": 59,
    "condition": "length(survey_unit_sessions[survey_unit_sessions$position == 60, ]$created) > 0 && date(tail(survey_unit_sessions[survey_unit_sessions$position == 60, ]$created, 1)) == today()",
    "if_true": 61,
    "description": "Skip reminder if already sent today"
}
```

#### Day counting for 10-day ESM

```json
{
    "type": "SkipBackward",
    "position": 90,
    "condition": "nrow(esm) < 50 && as.numeric(difftime(now(), baseline$created, units='days')) < 10.5",
    "if_true": 25,
    "description": "Continue if <10.5 days and <50 completions"
}
```

### PushMessage Unit

Sends a push notification to the participant's installed run (PWA). Needs the run's
manifest generated once in the admin UI and a `push_notification` item answered earlier;
see `patterns/pwa-esm.md`.

| Field | Description |
|-------|-------------|
| `topic` | Notification title (optional, inline R allowed) |
| `message` | Notification text (inline R allowed) |
| `priority` | `normal`, `high`, `urgent` |
| `time_to_live` | Seconds the push service keeps trying to deliver (default 86400); set it to the answer window |
| `badge_count` | App badge number |
| `vibrate`, `require_interaction`, `renotify`, `silent` | Booleans. Write all four: `require_interaction` and `renotify` become false when left out |

It never waits: it sends, records the result (`sent`, `no_subscription`, `error`, …) and
moves on. Tapping the notification opens the run with the participant's code, so a Wait
after it with `body` → survey takes them straight to the questions.

### Personalized Links Between Runs

To create a link from one run to another that carries the participant's session:

```r
# In an Email body or Pause body:
paste0('https://formr.example.org/acq-run/?ps=1&anchor=',
       stringr::str_sub(survey_run_sessions$session, 1, 20))
```

The `anchor` parameter pre-fills the acquaintance run with the participant's
truncated session code, enabling data linkage.
