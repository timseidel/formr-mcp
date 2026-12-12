# R in formr

Where R runs in a run (conditions, values, showif, knitr bodies, External units), the run-level `custom_r` store, secrets, and access to all participants' data.

## R Code in formr

formr evaluates R code via **OpenCPU** for dynamic content. R is used in:

### 1. Branch conditions

The `condition` field on Branch/SkipForward/SkipBackward units is an R expression
that must evaluate to `TRUE` (jump) or `FALSE` (continue):

```r
nrow(diary) < 20
```

```r
age >= 18
```

### 2. Item values (`value` column)

The `value` column on items can be an R expression. The `calculate` item type
always executes its `value` as R:

| Value | Effect |
|-------|--------|
| `nrow(friend_rate)` | Count of entries in this survey, including the current one (rows exist from entry) |
| `friend_list[, paste0("name_friend", friend_nr)]` | Lookup from another survey |
| `sticky` | Preserves last entered value |
| `ifelse(sex, "his", "her")` | Conditional text |
| `now()` | Current timestamp |

A fixed default is R too: write text, times and dates as R strings, e.g.
`"value": "\"08:00\""`. Unquoted, `08:00` is the R sequence `8:0` and the field shows `8`
(an empty time picker); `2026-12-12` is a subtraction. `analyze_run` warns about these.

### 3. Showif conditions

The `showif` column controls item visibility. It's an R expression that must
evaluate to `TRUE` (show) or `FALSE` (hide):

```r
age >= 18
```

```r
nrow(friend_rate) < friend_list$nr_friends
```

Use `//js_only` prefix for JavaScript-only conditions (no server round-trip):
```r
//js_only
nr_friends >= 1
```

### 4. Labels and body content (knitr)

Labels, Pause/Endpage bodies, and email bodies support R **knitr** inline code.
Wrap R code in:

- Inline: `` `r expr` `` — e.g. `` `r ifelse(sex == 1, "Lieber Teilnehmer", "Liebe Teilnehmerin")` ``
- Block: ```` ```{r} code ``` ```` — e.g. for plots, tables, datatables

formr renders knitr content by sending it to OpenCPU with a settings prefix:
```r
```{r settings, include=FALSE}
library(knitr); library(formr)
opts_chunk$set(warning=FALSE, message=FALSE, error=FALSE, echo=FALSE)
```
```

This means `library(formr)` is always available in knitr rendering.

#### Knitr in email bodies

Email bodies also support knitr. formr renders them as self-contained HTML emails
with `fig.retina=2` for high-quality plots. Images are embedded as CID attachments.
When `cron_only=1`, the email is only sent by the cron daemon — not during a
participant's browser visit. This is essential for reminder emails in diary/ESM studies.

#### Knitr in Pause/Wait bodies

Pause body content is rendered via knitr when it contains R code (`` `r ` `` or
`` ```{r} ``). For Pause units, `body` is display content. For Wait units, `body`
is the position number to jump to on click (not display content).

### 5. Pause/Wait timing with relative_to

The `relative_to` field on Pause/Wait units is an **R expression** that determines
when the pause expires:

- Returns a **POSIXct timestamp** → pause expires at `timestamp + wait_minutes * 60`.
  formr drops the time zone (run-semantics R-RVAL-2) and reads the clock time in the
  server's zone: a time built in UTC ends an hour early on a server in Berlin (probed). Build
  times in the server's local zone (`Sys.time()`, `as.POSIXct(x)` without `tz`), and check the
  deadline in `test_session` history.
- Returns **TRUE** → pause expires immediately
- Returns **FALSE** → pause never expires (waits indefinitely)
- If empty with `wait_minutes` set → defaults to `tail(survey_unit_sessions$created, 1)`

Common timing patterns:

```r
# Wait until next day 9 AM:
time_passed(hours = 1) && hour(now()) >= 9

# Wait 3 hours from when the last unit was visited, only during 9am-10pm:
library(lubridate)
time_passed(minutes = 180) && hour(now()) > 9 && hour(now()) < 22

# Wait until a specific condition on survey data:
date(now()) > as.Date(baseline$created) && hour(now()) >= 9
```

### 6. Referencing survey data

Access previously collected data using `survey_name$variable_name`:

- `demographics$age` — the `age` variable from the `demographics` survey
- `nrow(diary)` — number of rows of the `diary` survey for this participant, including a
  started but unfinished one (a row exists from the moment the survey is entered); count
  completed entries with `sum(!is.na(diary$ended))`
- `friend_list[, "name_friend1"]` — specific column from another survey
- `tail(diary$created, 1)` — timestamp of the most recent diary entry
- `diary$created` vector — all submission timestamps for the `diary` survey

System columns available in every survey: `created`, `ended`, `modified`.

### 7. survey_unit_sessions — tracking unit visits

`survey_unit_sessions` is a system data frame tracking **every unit visit** for the
**current participant only**. It does NOT contain rows for other participants.
To access data across all participants, use the formr V1 API anywhere in run R code (§8).

Key columns:

| Column | Description |
|--------|-------------|
| `created` | Datetime when this unit session was created |
| `ended` | When the session ended (NULL = still active) |
| `position` | Run position of the unit (not in base schema, accessible via joins) |
| `result` | Human-readable result string |

Common patterns:

```r
# When was the SMS at position 55 last sent?
tail(survey_unit_sessions[survey_unit_sessions$position == 55, ]$created, 1)

# Has a reminder (position 60) already been sent today?
date(tail(survey_unit_sessions[survey_unit_sessions$position == 60, ]$created, 1)) == today()

# What hour was the last SMS sent?
hour(last(survey_unit_sessions[survey_unit_sessions$position == 55, ]$created))
```

### 8. External unit R code

When an External unit's `address` field does **not** start with `http`, it is
evaluated as R code via OpenCPU. This enables:

- SMS gateway API calls via `httr::GET()`
- Phone number transformation
- Conditional redirects (return a URL string to redirect, or `FALSE` to move on)
- Cross-participant data queries via the formr V1 API (`formr_api_authenticate` + `formr_api_results`/`formr_api_sessions`)

The R expression has access to all the participant's run data, just like conditions.
The return value determines behavior:
- Returns **FALSE** → no redirect, advance to next unit
- Returns a **URL string** → participant is redirected to that URL
- Any other value → logged, advance to next unit

The `api_end` field controls what happens after execution:
- `api_end = 0` (default): formr immediately ends the unit session and moves on.
  Use this for fire-and-forget actions (e.g., sending an SMS).
- `api_end = 1`: formr does NOT auto-advance. It waits for the external service
  to call back via the formr API. Use this for integrations that need confirmation.

### 9. Run secrets

Never hardcode API credentials in External unit code. Use the run's `secrets`
setting to store them securely:

1. Add secret names (not values) to the run settings: `"secrets": ["sms_api_key", "sms_password"]`
2. Fill in the actual values in the formr admin interface (they're encrypted at rest)
3. Reference them in R code as `.formr$secret_<name>`:
```r
# In an External unit's R code:
sms_key <- .formr$secret_sms_api_key
sms_pw <- .formr$secret_sms_password
httr::GET(paste0("https://sms-gateway.example/send?user=", sms_key, "&pw=", sms_pw, "&to=", phone))
```

Secrets are conditionally injected — only those referenced in code are included
in the OpenCPU evaluation. Error messages are automatically redacted to prevent
leaking secret values.

### 10. Cross-participant data access (V1 API)

See *Accessing participant data* below.

### 11. Available R packages

formr's OpenCPU instance has many R packages pre-installed, including:
`lubridate`, `ggplot2`, `dplyr`, `tidyr`, `DT`, `knitr`, `formr`, `httr`,
`stringr`, `purrr`, `psych`, `data.table`, and others from CRAN.

### 12. Robust R condition patterns

Real studies need defensive R code that handles missing data, empty data frames,
and edge cases. Here are proven patterns:

#### Safe data frame existence checks
```r
# Check if a survey has been completed at all
if (!exists("my_survey") || is.null(my_survey) || nrow(my_survey) == 0) {
    FALSE  # survey not yet completed
}
```

#### Safe last-value access
```r
# Access the most recent value, handling NULL/empty cases
if (length(my_survey$variable) == 0 || all(is.na(my_survey$variable))) {
    FALSE  # no data available
} else {
    tail(my_survey$variable, 1) == 1
}
```

#### 24-hour inactivity detection
```r
nrow(esm) > 0 &&
as.numeric(difftime(now(), tail(esm$created, 1), units = "hours")) > 24
```

#### Day counting from baseline
```r
library(lubridate)
as.numeric(difftime(today(), as.Date(tail(baseline$created, 1)), units = "days")) >= 5
```

#### Named R function in conditions
For complex logic, define a function and call it:
```r
is_eligible <- function() {
    if (is.null(screening)) return(FALSE)
    screening$age >= 14 && screening$age <= 18 &&
    screening$german == 1
}
is_eligible()
```

#### recipient_field patterns in Email units
The `recipient_field` on Email units can be:
- `"most recent reported address"` (default) — uses the most recent email-type item
- `"survey_name$item_name"` — references a specific email item (e.g., `"baseline$email_address"`)
- An R expression that returns an email address string

## Custom R functions and secrets (run level)

formr lets a run define shared R and encrypted secrets at the run level, both injected into
every R evaluation context. They are the analogue of custom CSS/JS, and they let runs stay DRY
and keep credentials out of the structure.

Both live in the run **settings** (so they round-trip in the structure file under
`settings.custom_r` and `settings.secrets`), and both are exposed by the v1 API.

### Custom R functions (`custom_r`) — keep runs DRY

Define named functions and global variables once. formr injects them **before every R
evaluation**, so they are callable by name in `showif`, item `value`, branch `condition`,
note labels, Page/Email bodies, and External code.

- **The one hard rule:** a custom_r function **cannot see variables defined in inline R code**.
  It only sees its own arguments and globals. So pass survey data in explicitly.
- **Pass columns, not whole surveys.** formr gives a unit only the survey columns whose names
  (or scale stem) occur in that unit's own code, so `score(mysurvey)` hands the function a
  data frame without the item columns it reads inside. Write `score(mysurvey$item_1,
  mysurvey$item_2)` (or name the columns in the call some other way).
- Keep it in `settings.custom_r` of `run.json` and upload it with the structure, so
  `analyze_run` sees it too (its check for functions given a whole survey needs it).
  `update_run_settings(name, {"custom_r": "..."})` also works and writes the value into
  `run.json`; an upload never blanks a non-empty `custom_r` on the server.

```r
# --- custom_r (defined once) ---
is_done <- function(ended_col) {
  !is.null(ended_col) && length(ended_col) > 0 && !all(is.na(ended_col))
}

# --- anywhere in the run (condition / value / showif / body) ---
is_done(VIBE_SQ1_ready$ended)   # pass the column in; the function can't see it otherwise
```

**`formr_api_authenticate()` does NOT work in `custom_r`.** The
auto-injected OAuth token (see `data-access`) is only available inside
**unit-level** R evaluation contexts: branch conditions, item `value`/`showif`,
labels, bodies, and External unit code. `custom_r` is sourced separately at
run boot and does not go through the token-minting pipeline. If you need
cross-participant data access, put `formr_api_authenticate()` in a
`calculate` item's `value` instead — formr sees the call there and injects
the token.

Good candidates to factor out: the long `exists()/is.null()/length()/is.na()` guards that
appear in many conditions, `safe_parse_json()` for JSON-state stores, phone-number
normalisation for SMS, and scoring formulas reused across surveys. See the `dry-r-functions`
pattern.

### Run secrets — encrypted credentials

Store API keys / gateway passwords as **encrypted, write-only** run secrets instead of
hardcoding them in External units.

- **Naming:** letters, digits, underscore (`[A-Za-z0-9_]+`), e.g. `api_key`.
- **Access in R:** the literal form `.formr$secret_<name>` — a secret named `api_key` is
  available as `.formr$secret_api_key`. Works in showif, value, label, body, condition, etc.
- **Selective injection:** a secret is only sent to the R environment when your code
  **literally contains** `.formr$secret_<name>`. Dynamic access like
  `get(paste0(".formr$secret_", var))` will NOT trigger injection — always use the literal form.
- **Write-only:** once saved the value is never shown again, and it is auto-redacted from
  result logs (including escaped forms). Set/replace values in the admin UI (Settings →
  Secrets).
- **Round-trip:** the structure export lists secret **names** (not values) under
  `settings.secrets`. Importing a structure with `secrets` names creates placeholder entries so
  the admin knows which values to fill in; values themselves are never carried in the structure.

```r
# Read a gateway credential from a run secret (never hardcode it):
httr::GET("https://gate.example.com/send", query = list(
  id = .formr$secret_sms_id, pw = .formr$secret_sms_pw, msg = body))
```

**Not for the formr v1 API secret.** Cross-participant data access uses
`formr_api_authenticate()` with no arguments — formr auto-injects a run-scoped token. Don't
store the API secret here. See `data-access`.

## Accessing Participant Data in formr

### The boundary: system frames vs. V1 API

| Data source | Scope | When to use |
|-------------|-------|-------------|
| `survey_unit_sessions` | Current participant only | Timing, deduplication, dropout detection |
| Survey data frames (`diary`, `baseline`, …) | Current participant only | Personalising content, conditional logic |
| formr V1 API (`formr_api_*`) | ALL participants, ALL runs | Counts, aggregate checks, cross-run lookups |

If you need a number, percentage, or list that covers **more than one participant**,
you need the V1 API.

### When to reach for the V1 API

Reach for `formr_api_*` whenever you need to:

- Count how many participants completed a run or survey
- Check whether a participant's acquaintance / partner has already submitted data
- Join data across two separate runs (e.g., target run + nominator run)
- Detect global study state (e.g., "has wave 2 begun?")
- Query session statuses or current positions across all participants

### Two usage contexts

#### A — Inside any R code within a formr run

R code is evaluated by formr's OpenCPU server in many contexts: Branch conditions,
survey item `value`/`showif` fields, item/choice `label` knitr, Page/Endpage bodies,
Email bodies, and External unit code. The V1 API is available in all of them.

**formr auto-injects an OAuth token** when it detects `formr_api_authenticate(` in
the code. It mints a 180 s token (scopes: `data:read session:read session:write run:read`)
for the run owner and injects it into `.formr$access_token`, `.formr$host`, and
`.formr$run_name`. Call `formr_api_authenticate()` with **no arguments** — no secrets,
no setup required.

The auto-token is **run-restricted** (current run only). For a different run, store
OAuth credentials as run secrets (see §B.2 below) and pass them explicitly.

**Exception**: Email subject lines and push notification titles are rendered as
plaintext — they do not go through R evaluation and cannot use the V1 API.

```r
library(formr)

# ── Same run: no arguments, token auto-injected ──────────────────────────────
formr_api_authenticate()

# Count all participants in this run
all_sessions <- formr_api_sessions(.formr$run_name)
nrow(all_sessions) >= 10   # TRUE/FALSE → branch condition

# ── Different run: credentials from run secrets ───────────────────────────────
formr_api_authenticate(
  client_id     = .formr$secret_api_client_id,
  client_secret = .formr$secret_api_client_secret,
  host          = .formr$host
)
acq <- formr_api_results("acq-run")
n_completed <- nrow(acq[!is.na(acq$acq_name_1), ])
n_completed >= 3   # TRUE/FALSE → branch condition
```

Return value semantics for External units:
- `FALSE` → advance to next unit
- A URL string → redirect participant there
- Any other value → logged, advance to next unit

#### B — In the researcher's own RStudio session

The same `formr_api_*` functions work identically outside formr. Researchers run
this locally to download and analyse data.

```r
library(formr)

# Interactive authentication (stores token in OS keyring)
formr_api_authenticate(
  client_id     = "your-client-id",
  client_secret = "your-client-secret",
  host          = "https://formr.example.org"
)

# Download and process all participant data for a run
results <- formr_api_results("my-diary-run")
head(results)

# List all sessions with current positions
sessions <- formr_api_sessions("my-diary-run")
table(sessions$position)
```

> Agents may run this kind of code (or use the MCP's `pull_results`) during
> development and pretests. Follow the data policy in `SKILL.md`: test sessions by
> default, ask before touching data that might be from real participants, keep data in
> files rather than pasting it into the conversation.

### Key V1 API functions

| Function | Returns | Notes |
|----------|---------|-------|
| `formr_api_authenticate()` | token (invisible) | No-args inside External units — token auto-injected |
| `formr_api_authenticate(client_id, client_secret, host)` | token (invisible) | Explicit creds for RStudio or cross-run access |
| `formr_api_results("run")` | data.frame | All participants, processed (types recognised, scales aggregated) |
| `formr_api_fetch_results("run", join=FALSE)` | list of data.frames | Raw unprocessed, one per survey |
| `formr_api_sessions("run")` | data.frame | All sessions: session code, created, ended, position |
| `formr_api_session_action("run", session_codes, action)` | invisible | Move/end/toggle sessions; actions: `"end_external"`, `"move_to_position"`, `"toggle_testing"` |

### Setting up credentials

#### For External units accessing the current run

No setup required. formr auto-injects a run-scoped token whenever
`formr_api_authenticate(` appears in the code. Call `formr_api_authenticate()`
with no arguments.

#### For External units accessing a different run (run secrets)

1. Add secret names (not values) to run settings:
   ```json
   "secrets": ["api_client_id", "api_client_secret"]
   ```
2. Fill in actual values in the formr admin interface (encrypted at rest).
3. Reference in R code as `.formr$secret_api_client_id`, `.formr$secret_api_client_secret`.
4. The credential needs `data:read` scope and the target run in its allowlist.

#### For RStudio (researcher's own session)

Pass explicit credentials to `formr_api_authenticate()`. These can be stored in
the OS keyring via `formr_store_keys()` to avoid hardcoding.

### Common patterns

#### Count completions in the current run (External unit)
```r
library(formr)
formr_api_authenticate()   # auto-injected token, no args needed
sessions <- formr_api_sessions(.formr$run_name)
sum(!is.na(sessions$ended))  # participants who finished
```

#### Check if a linked run has a matching entry (cross-run, needs secrets)
```r
library(formr)
formr_api_authenticate(
  client_id     = .formr$secret_api_client_id,
  client_secret = .formr$secret_api_client_secret,
  host          = .formr$host
)
acq <- formr_api_results("acq-run")
any(acq$target_code == .formr$login_code, na.rm = TRUE)
```

#### Download data in RStudio
```r
library(formr)
formr_api_authenticate(
  client_id     = "your-client-id",
  client_secret = "your-client-secret",
  host          = "https://formr.example.org"
)
results <- formr_api_results("my-diary-run")
head(results)
```

#### Fetch raw results for two surveys separately
```r
raw_list <- formr_api_fetch_results("my-run", join = FALSE)
baseline <- raw_list[["baseline"]]
diary    <- raw_list[["diary_survey"]]
nrow(diary)
```
