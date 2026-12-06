# Best Practices

## ⚠️ Critical: Page/Endpage Permanently End the Run

**This is the #1 most common mistake in formr run design.**

`Page` and `Endpage` units **permanently end the run session**. They set
`end_session = true` and `end_run_session = true`. The participant **cannot
advance past them** — there is no "Continue" button.

**Every unit that comes after a Page/Endpage in position order (without a branch
redirecting around it) is unreachable.** Entire study phases become invisible.

### What to use instead

| Scenario | ❌ Don't use | ✅ Use |
|----------|-------------|--------|
| Waiting between phases | Page | Pause (displays `body` content while waiting) |
| Click-through to continue | Page | Wait (lets participant click through via `body` position) |
| Informational text only | Page | Survey with `note` items |
| Thank-you / exclusion end | Endpage | Endpage (this IS the correct use) |
| Feedback at study end | Endpage | Endpage (correct) — but only at the true end |

### The Pause vs Wait difference

- **Pause**: Displays `body` content (markdown/knitr). No user interaction possible.
  Only cron advances past a Pause when the timer/condition expires.
- **Wait**: The `body` field is an **integer position** to jump to on click.
  If the participant arrives, they click through. If only cron arrives,
  it waits until the timer expires, then advances to the next position.

### Common ESM mistake pattern
```
❌  Survey → Page("instructions") → Pause → Survey → ...
   (Page ends the session, everything after is unreachable!)

✅  Survey → Pause(body="instructions...") → Survey → ...
   (Pause displays instructions and lets cron advance when ready)
```

## Run Design

**Position spacing**: Use gaps (10, 20, 30, ...) so you can insert units between
existing ones. Never use consecutive positions (1, 2, 3) unless the run is final.

**Branch always has a fallthrough**: Make sure there's a default path when all
branch conditions are FALSE. The fallthrough continues to the next position.

**Test with a small session**: Before launching, create a test session with
`testing=true` and walk through the entire run.

**Cron for automated actions**: Set `cron_active=1` in settings and use
`cron_only=1` on Email units that should only fire from cron, not on first visit.

**24-hour dropout detection**: For ESM studies, include a SkipForward that checks
whether the last survey completion was >24 hours ago and redirects to an
exclusion Endpage or a keep-in-loop Survey for staff intervention.

**Reminder deduplication**: Use `survey_unit_sessions` to check whether a reminder
has already been sent today, avoiding duplicate emails on the same day.

## Survey Design

**Inline survey_data**: Embed surveys directly in the run structure via
`survey_data` on Survey units. Each survey defines `name`, `items[]`,
and optional `settings{}`.

**Items as JSON objects**: Each item has fields: `type`, `name`, `label`,
`optional` (0/1), `class`, `showif`, `value`, `choice_list`, `type_options`,
`choices`, `block_order`, `item_order`. Set `label_parsed` equal to `label`.

**Inline choices**: Use the `choices` field instead of a separate choices
sheet. Object format gives explicit key-value pairs; array format uses
values as labels.

**Shared choice lists**: Define choices on one item (e.g. a `mc_heading`),
then reference them via `choice_list` on other items. No separate sheet needed.

**Page breaks with submit**: A `submit` item creates a page break. Items
before it are one page. Multiple submit items = multi-page survey.

**Showif for adaptive questioning**: Use `showif` to show/hide items based on
previous answers. Prefix with `//js_only` for instant client-side response.

**Calculate for computed values**: Use `calculate` items for on-the-fly
computations. The R expression in `value` runs when the page is submitted.

**Validation via type_options**: Set min/max on numbers, patterns on text,
auto-submit on submit buttons.

**Sticky values**: Use `value = "sticky"` on items to preserve the last entered
value (useful for diary studies).

## Email Units

**recipient_field patterns**:
- `"most recent reported address"` (default) — uses the most recent email-type survey item
- `"survey_name$item_name"` — references a specific email item from a specific survey
- Any R expression that returns an email address string

**cron_only on reminders**: Set `cron_only: 1` on Email units that should only be
sent by the cron daemon. When a participant visits a `cron_only` Email unit, no
email is sent and the unit is immediately completed. This prevents duplicate
reminder emails when a participant logs in.

**Knitr in email bodies**: Email bodies support `` `r expr` `` inline R and
`` ```{r} ``` `` code chunks. Use these for personalized greetings:
```r
`r ifelse(demographics$gender == 1, "Lieber Teilnehmer", "Liebe Teilnehmerin")`,
```

## External Units

**URL vs R code**: When `address` starts with `http`, it's a redirect URL.
Otherwise, it's R code executed via OpenCPU. This means you can put entire
R scripts in `address`:

```r
# In the address field of an External unit:
library(stringr)
number <- str_replace_all(baseline$phone, " ", "")
body <- paste0("Please complete the survey: ", "https://study.example.org/esm/")
httr::GET(paste0("https://sms-gateway.example/send?to=", number, "&msg=", body))
FALSE  # return FALSE to move on without redirecting
```

**api_end field**:
- `api_end = 0` (default): formr immediately ends the unit session after execution.
  Use for fire-and-forget actions like sending an SMS.
- `api_end = 1`: formr waits for an external service to call back. The unit session
  stays open until the callback is received or `expire_after` minutes pass.

**Secrets for credentials**: Never hardcode API keys in External unit code.
Store them in run secrets and access via `.formr$secret_<name>`.

## R Code

**Reference surveys by name**: The survey name becomes the data frame name.
`demographics$age` accesses the `age` variable from the `demographics` survey.

**nrow() for counting**: `nrow(diary)` counts how many times the `diary` survey
has been filled out. Useful for loop conditions.

**tail() for most recent**: `tail(diary$created, 1)` gives the most recent
submission timestamp. Essential for dropout detection.

**lubridate for timing**: Use `library(lubridate)` for date arithmetic in pause
conditions and showif expressions.

**survey_unit_sessions for deduplication**: This system data frame tracks every
unit visit. Use it to check when an SMS was last sent or whether a reminder
was already sent today.

**Package availability**: OpenCPU has many CRAN packages. If you need one that's
not installed, it needs to be added to the OpenCPU Dockerfile.

## Common Mistakes

1. **Page/Endpage blocking the flow** — `Page` and `Endpage` permanently end
   the run session. Every unit after them (in position order, without a branch
   redirecting around them) is unreachable. Use `Pause` for informational text
   and `Wait` for click-through points instead.
2. **Survey unit without study_id or survey_data** — a Survey unit must either
   reference an existing survey (`study_id`) or include inline `survey_data`.
   Without one of these, the survey won't work. When embedding `survey_data`,
   also include the original `study_id` if the survey already exists on the
   server (the API preserves the link).
3. **Wrong account_id on Email units** — the email account must be owned by the
   run owner. Check ownership before importing.
4. **Branch if_true points to itself** — creates an infinite loop. Always point
   to a different position.
5. **Missing cron_active** — Pause/Wait/Email units won't process without
   `cron_active=1` in settings.
6. **Overlapping position numbers** — duplicates cause undefined behavior.
   Always use unique positions.
7. **Using `null` to clear settings** — when clearing a run setting field (e.g.
   `header_image_path`), passing `null` may be silently ignored by the formr
   API. Use an empty string `""` instead: `update_run_settings(name,
   {"header_image_path": ""})`.
8. **Wait body as display content** — in `Wait` units, `body` is a position
   number for click-through redirect, NOT display content like Pause. If you
   put HTML/markdown in a Wait body, it will try to jump to that position number
   and fail.
9. **Hardcoded credentials in External units** — never put API keys or passwords
   directly in R code. Use run secrets (`.formr$secret_<name>`) instead.
10. **Ignoring survey_unit_sessions** — this table is essential for ESM studies.
    Use it to track when notifications were sent and implement reminder
    deduplication.
11. **Using use_paging or page_items in survey settings** — these are legacy
    "Custom Paging" controls. They are no longer supported. Use `submit` items
    in the item list to create page breaks instead. A `submit` item creates a
    page break: all items before it render as one page.
12. **Setting use_material_design to 1 in run settings** — Material Design is a
    legacy theme that is not supported. Use `custom_css` to style the survey
    appearance instead.
