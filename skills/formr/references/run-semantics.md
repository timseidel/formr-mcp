_Copied from the formr handbook (https://timseidel.github.io/website/formr/spec/run-semantics.md) by scripts/sync_patterns.py; edit it there. The conformance cases are at formr/spec/run-semantics.cases.json in that repo._

# formr Run Semantics

Operational model of how formr executes a run for one participant. Written for agents
that design, check, or simulate runs (formr-mcp `analyze_run`, `run_scenarios`, a future
reference simulator). Human-readable explanations of single mechanisms are in the
handbook's concept pages; this document is the consolidated, precise model.

**Evidence tags.** Every rule carries one or more:

- `[T:Cnn]`: tested end to end on the engine by conformance case `Cnn` in
  [`run-semantics.cases.json`](run-semantics.cases.json) (harness:
  `scripts/probe_run_semantics.sh`; participant steps are real HTTP requests, queue
  steps replicate `UnitSessionQueue::processQueue`).
- `[P:page]`: tested by the probe of a handbook concept page (`skip`: About Skip
  Conditions, `expiry`: About Survey Expiry, `pause`: About Pause Timing, `data`: About
  Data Representation in R, `scope`: About Data Scope, `boundary`: About Execution
  Boundaries, `runs`: About Surveys and Runs).
- `[S:File:line]`: from the source only (paths under `application/`, v1.15.0). Treat as
  lower confidence.

Notation: `σ` run session, `u` unit session, `U` unit, `p` position, `now` the server
clock (PHP `time()`, zone `settings['timezone']`, default Europe/Berlin). `→` "leads to".

---

## 1. Static Structure

```
Run      = { name, public ∈ {0,1,2,3}, cron_active ∈ {0,1}, custom_r, units: Placement* , specials }
Placement= { run_unit_id, p ∈ ℕ (unique per run), U }
U        = { id, type ∈ UnitType, config }          -- one U may be placed at several p, in several runs
UnitType = Survey | Pause | Wait | SkipForward | SkipBackward | Email | PushMessage
         | External | Shuffle | Page            -- Page = "Stop Point", exported as "Endpage"
Survey U = SurveyStudy { name, items, results_table, expire_invitation_after (X),
                         expire_invitation_grace (Y), expire_after (Z), use_paging, ... }
```

- R-STRUCT-1. Positions are integers, unique per run, order = execution order; gaps are
  irrelevant (`next(p)` = smallest placed position `> p`). `[S:Run.php:787-808]`
- R-STRUCT-2. A survey's settings and results table belong to the SurveyStudy, not to the
  placement: every placement of the survey, in every run, shares them. `[P:runs]`
- R-STRUCT-3. `Privacy` exists as a class but is not instantiable (not in
  `RunUnitFactory::SupportedUnits`, no table). Ignore it. `[S:RunUnit.php:5]`
- R-STRUCT-4. Run export JSON (`run.json`) attribute names per type
  (`export_attribs`): base `type, description, position, special`; Survey `+survey_data`;
  Pause/Wait `+wait_until_time, wait_until_date, wait_minutes, relative_to, body`;
  SkipForward/SkipBackward `+condition, if_true, automatically_jump,
  automatically_go_on`; Email `+subject, account_id, recipient_field, body, cron_only`;
  PushMessage `+message, topic, priority, time_to_live, badge_count, vibrate,
  require_interaction, renotify, silent`; External `+address, api_end, expire_after`;
  Shuffle `+groups`; Page `+body, title`. `[S]`
- R-STRUCT-5. For a Wait, `body` is a run position (jump target), not text. Run import
  does not rebase it by the import offset. `[S:Wait.php; Run.php:~1818]`

## 2. Dynamic State

```
σ = { position: p | null, ended: time | null, current_unit_session_id, testing, ... }
u = { id, U, run_unit_id, iteration ≥ 1, created, expires: time | null,
      queued ∈ {0, 1 (TO_EXECUTE), 2 (TO_END), -9 (SUPERSEDED)},
      ended: time | null, expired: time | null, result, result_log,
      state ∈ {PENDING, WAITING_USER, WAITING_TIMER, ENDED, EXPIRED, SUPERSEDED} }
live(u)    ⇔ u.ended = null ∧ u.expired = null
current(σ) = newest live u of σ with u.U = unit at σ.position ∧ u.queued ≠ -9
```

- R-US-1. `current(σ)` is derived from `position` by query; `current_unit_session_id` is
  only consulted after `σ.ended` is set. `[S:RunSession.php:723-801]`
- R-US-2. `iteration` counts unit sessions per (σ, placement), from 1. Each entry into a
  placement (loop pass, jump back) creates a new `u`. `[T:C02]`
- R-US-3. `state` is a derived, secondary column. `queued`, `ended`, `expired` are
  authoritative. A Survey without expiry waits for the participant in state `PENDING`
  (not `WAITING_USER`); `WAITING_*` is written only when a deadline is queued (Survey,
  External, Page → `WAITING_USER`; all other types → `WAITING_TIMER`). `RUNNING` is never
  written. `[T:C01,C17,C22] [S:UnitSessionQueue.php:24-47,258-274]`
- R-US-4. `result` labels: an explicit end reason, else the label logged in the same pass,
  else the type default (`survey_ended`, `pause_ended`, `wait_ended`, `external_ended`,
  Page `ended`). `expire()` always writes `expired`. A survey completed by the participant
  therefore records `survey_completed`, not `survey_ended`. `[T:C01,C15,C17] [S:UnitSession.php:666-773]`
- R-US-5. `σ.ended` is terminal for routing: no `run_to` or `moveOn` acts on an ended σ;
  only an admin "send to position" (`forceTo`) revives it. `[T:C24] [S:RunSession.php:422-433,672-694]`

## 3. Events

| Event | Context | Entry point |
|---|---|---|
| `Visit` | participant GET of `/<run>/?code=c` | `Run::exec` → `σ.execute()` |
| `Submit` | participant POST of a survey page; counts as submission only if `session_id` = `current(σ).id` | same |
| `Tick(u)` | queue daemon, for each `u` with `queued ≥ 1 ∧ expires ≤ now ∧ run.cron_active = 1` | `σ.execute(u, executeReference = (u.queued = 1))` with `cron = true` |
| `AdminForceTo(p)` | admin/API `move_to_position` | end `current` with reason `manual_admin_push` (survey not marked complete), `runTo(p, revive)` |
| `AdminMoveOn` | admin "next", API `advance` | end `current` with reason `moved`, `moveOn` |
| `ApiExecute` | API `execute` | `σ.execute()` as a web request (¬cron) |
| `ApiEndExternal` | API `end_external` | marks the newest live External `ended`/`external_ended`; does **not** move on |

- R-CTX-1. Two independent flags. `cron` (= `σ.user.cron`) is true only for queue passes
  (and the stall sweep); it changes unit behavior (Page, Wait, Skip flags, External, Email
  `cron_only`). `console` (= PHP CLI) changes only locking, the redirect guard, and
  `runTo` execution. A participant request is `¬cron ∧ ¬console`. Admin actions are not
  cron. `[T:C01,C12,C14,C26] [S:UnitSession.php:1292; RunSession.php:255-264,505]`
  Tooling note: in a PHP CLI script every `Model` starts with `cron = true`
  (`Model.php:40`); set `user->cron = false` to emulate a participant.
- R-CTX-2. Test sessions (`σ.testing = 1`, as created by formr-mcp scenarios and the
  admin "test" links) follow the same execution rules; `testing` only adds debug output
  and separate metrics. `[T:C38] [S:Functions.php:125-136]`
- R-API-1. `move_to_position p` (API, web context): ends `current` as `manual_admin_push`
  (results row not marked `ended`), creates the unit session at `p` but does **not**
  execute it (`runTo` executes only in console); the next visit or `execute` runs it.
  `[T:C25,C45]`
- R-API-2. `advance`: ends `current` as `moved` (a survey is not completed), then
  `moveOn` and the cascade run immediately in a non-cron context, so a Stop Point
  reached ends σ. On a held Wait it continues at the **next** position, not at `body`
  (this is what formr-mcp's `skip_wait` does). `[T:C26,C28]`
- R-API-3. `execute` runs the engine as a participant would without rendering a page:
  non-cron rules apply (a held Wait jumps to `body`, a Stop Point ends σ). `[T:C27,C45]`
- R-API-4. `end_external` ends the newest live External (`external_ended`) and does not
  move on; it is a no-op answering 200 if none is live. `[T:C29]`
- R-ACCESS-1. Access gate: owner ∨ `σ.testing` ∨ (`public ≥ 1` ∧ σ exists) ∨
  `public ≥ 2`. A started participant of a run set to `public = 0` without a service
  message page gets HTTP 403; σ is unchanged and resumes when the run is reopened.
  `[T:C23] [S:Run.php:1520-1544]`
- R-ACCESS-2. **Defect (v1.15.0).** If the run has a service message page, the refused
  visitor is shown it through `executeTest()`, and its Page output `end_run_session`
  ends the visitor's real σ. After reopening, the participant sees the old current survey,
  can complete it, but the run never advances (blank page). Never toggle `public` to 0 on
  a running study that has a service message page. `[T:C24]`

## 4. The Execute Loop

One request = one `execute()` call chain under a per-σ lock (MySQL `GET_LOCK`; 10 s for
web, 0.1 s for queue; queue rows that miss the lock are retried next pass).

```
execute(ref = null, execRef = false):
  reload σ
  if σ.ended:  web → re-render current_unit_session_id's unit (e.g. the Stop Point page)
               queue → ref.end('ended_by_queue_rse'); dequeue
  if count > MAX (10):               halt request (σ not ended)                      R-EXEC-3
  if σ.position = null:              σ.position ← first(run)
  c ← current(σ)
  if ref ∧ c ∧ ref = c ∧ ¬execRef:   (queued = 2 deadline) verdict ← revalidate(c)
                                     'end' → (Survey|External ? expire : end)(c); moveOn()
                                     else → stop (re-queued or dequeued)
  if ref ∧ c ∧ ref ≠ c:              dequeue ref; stop
  if ¬c ∧ position = first:          moveOn(starting)
  if ¬c:                             repair (create u if placement never had one) or moveOn()
  return step(c)

step(u):  count += 1;  r ← unitExecute(u)          -- §5, §6
  (A) exactly one of:  r.expired → expire(u)  |  r.end_session → end(u, r.end_reason)
                       |  r.queue → queue(u, r.queue); RETURN body r.content
  (B) r.wait_user ∨ r.wait_opencpu → RETURN (empty body)
  (C) r.redirect:  Survey → RETURN redirect
                   other: console → RETURN;  web → moveOn(execute = false); RETURN redirect
  (D) r.run_to → runTo(r.run_to, execute = true)
  (E) r.move_on → moveOn()
  (F) r.end_run_session → σ.end()            (falls through)
  (G) r.content → RETURN body
  (H) otherwise → moveOn()                    -- empty output advances WITHOUT ending u

moveOn():  σ.position ← next(position); persist
           if a unit is placed there: create u; execute()
           else: σ.end()   -- position stays at the last unit                     R-MOVE-2
runTo(p):  if σ.ended ∧ ¬revive: no-op
           if no unit at p: alert + notify admin, return false (position unchanged)
           create u at p (iteration + 1; still-queued siblings → SUPERSEDED); persist p; execute
```

- R-EXEC-1. A blocking unit stops the cascade; the participant stays there across visits,
  and repeated visits do not create new unit sessions. `[T:C01]`
- R-EXEC-2. Automated units run in the same request as the event that reached them, with
  the context (cron or not) of that event. `[T:C01,C12]`
- R-EXEC-3. Ceiling: one request executes at most 11 units (`MAX = 10`, strict `>` on
  entry). The 12th unit session is created (`PENDING`, `queued = 0`) but not executed;
  the queue cannot see it; the next participant visit (or the stall sweep, if deployed)
  continues it. `[T:C19] [S:RunSession.php:310,868]`
- R-EXEC-4. Precedence inside (A) is `expired > end_session > queue`. Keys `expired`,
  `end_session`, `wait_*` are tested with `!empty`; `queue, redirect, run_to, move_on,
  end_run_session, content` with `isset` (so `move_on => false` still moves on).
  `[S:RunSession.php:460-533]`
- R-MOVE-1. `next(p)` skips gaps; `runTo` to a position without a unit is a no-op with
  admin notification. `[T:C11] [S:RunSession.php:672-721]`
- R-MOVE-2. Moving past the last unit ends σ; `position` stays at the last unit. A run
  without a final Stop Point therefore ends participants silently. `[T:C18]`

### unitExecute(u) — common prefix for all units

```
if U no longer placed:            → {end_session, end_reason: unit_removed_from_run, move_on}
E ← U.expirationData(u)           -- merged into r
if U ∈ {Pause, Wait, Skip*} ∧ (E.check_failed ∨ E.expire_relatively = false):
    E.expires ← now + backoff(u), E.queued ← 1                                     R-BACKOFF-1
if E.expires empty:               (Survey: clear stored expires); not expired
elif E.end_session:               r.end_session
elif E.expires < now:             Pause/Wait → r.end_session; others → EXPIRED
elif E.queued:                    r.queue ← {E.expires, E.queued}
if EXPIRED:                       → {expired, move_on}
if r.end_session:                 → {end_session, move_on}   -- U.output() NOT called
r ← r ⊕ U.output(u)                                           -- output keys override
```

- R-BACKOFF-1. Re-check delay by age of `u` (`now − u.created`): `< 1 hr` → 10 min,
  `< 1 day` → 1 hr, else 6 hr; `queued = 1`. Used by halted skips, Pause
  `relative_to` FALSE/error. Retries never stop; each failure notifies the admin.
  `[T:C05,C16] [P:skip,pause]`

## 5. Unit Rules

Each row: condition → result keys → effect. "Blocks" = stays current after the request.

### 5.1 Survey

- R-SURVEY-1. Entering creates the results row (`created = now`) and the
  `survey_items_display` rows before any answer; result `survey_started`. `[T:C01] [P:runs]`
- R-SURVEY-2. Output: valid submission → `redirect` (PRG; no move on); page load with all
  items answered → `{end_session, move_on}`, result `survey_completed`, results row
  `ended = now`; otherwise → `content` (form). Blocks. A paged survey stays the same `u`
  across pages and completes after the last page. `[T:C01,C02,C37] [P:boundary]`
- R-SURVEY-3. Expiry (`X, Y, Z` minutes; 0 = unset). `started` ⇔ first save more than
  2 s after `u.created`. Not started: `expires = u.created + X` (if X > 0). Started:
  `expires = min(u.created + X + Y [if Y > 0], last_activity + Z [if Z > 0])`; none → never.
  Deadline queued `TO_END` (state `WAITING_USER`); at the deadline the queue expires `u`
  (`result = expired`, results row `expired = now`) and moves on. `[T:C17,C43] [P:expiry]`
- R-SURVEY-4. A survey reached by a queue cascade executes (creates its row, stores
  automatic items with console values) and blocks. `[S]`

### 5.2 Pause

- R-PAUSE-1. End time (first applicable): stored future deadline (frozen once armed) →
  stored past `TO_END` deadline → end; `wait_minutes` (with `relative_to` date or arrival)
  → `relative_to + minutes`, ignoring time/date; `relative_to` date (+ `wait_until_time`
  replacing the clock time); `wait_until_date`/`wait_until_time` (time only: today, or
  tomorrow if already past at arrival); nothing set → ends at once. `[P:pause] [T:C01]`
- R-PAUSE-2. While holding: `content` = rendered body (participant sees it), deadline
  queued `TO_END`, state `WAITING_TIMER`. At the deadline the queue ends it
  (`pause_ended`) and the cascade continues under cron. A participant visit after the
  deadline also ends it. `[T:C01,C39,C42,C46,C47] [P:pause]`
- R-PAUSE-3. `relative_to` returning TRUE → end now; FALSE → hold with backoff re-check
  (R-BACKOFF-1); NA, number, non-date string, or error → `check_failed`, backoff, admin
  notified. With `wait_minutes`, TRUE/FALSE are errors. `[T:C16] [P:pause]`
- R-PAUSE-4. Pauses end without a participant only if `run.cron_active = 1`. `[P:pause,expiry]`

### 5.3 Wait ("Waiting Time")

Same configuration and end time as Pause; `body` = jump position.

- R-WAIT-1. Any non-cron execution before the deadline (including the participant's own
  cascade that first reaches the Wait, an admin move, an API execute) →
  `{end_session, end_reason: wait_ended_by_user, run_to: body}`: jumps to `body`
  immediately. A Wait directly after a survey is therefore skipped over to `body` for the
  participant who completes the survey, and so is a Wait reached from a survey through
  automated units (e.g. the target of a SkipBackward that closes a prompt loop: every
  completion opens the Wait's `body` again, C40). Only a Wait reached by the queue (a
  Pause before it) holds. `[T:C13,C14,C27,C38,C40,C47]`
- R-WAIT-2. Under cron before the deadline → `wait_user` + queued `TO_END` (holds,
  `WAITING_TIMER`); at the deadline the queue ends it (`wait_ended`) and moves to the
  **next** position. `[T:C14,C15,C28,C42,C46,C47]`
- R-WAIT-3. The default anchor for `wait_minutes` is the Wait's own arrival, not the
  previous unit (the code meant for that is unreachable). `[S:Wait.php:30-43]`

### 5.4 SkipForward / SkipBackward

The two types are identical except for the editor; direction is `if_true` relative to `p`.
The condition `C` is evaluated once per pass (R §6), result `v` (PHP value):

| # | `v` | Result | Effect |
|---|---|---|---|
| 1 | R error, OpenCPU down, empty code | `error_opencpu_r` | halt (backoff) |
| 2 | `logical(0)`, `NULL` | `error_opencpu_r` | halt |
| 3 | nested list | `error_opencpu_r` | halt |
| 4 | logical `NA` | `error_opencpu_r` | halt |
| 5 | number (not bool), `round(v) ≥ 2`, unit at `round(v)` | `skip_to` | jump to `round(v)`, ignores `if_true` and flags |
| 6 | same, no unit there | `skip_to_invalid` | continue to `next(p)`, admin notified |
| 7 | else coerce: `true/false` as is; string parseable as date-time: past/now → TRUE, future → FALSE; otherwise PHP truthiness | | |
| 8 | TRUE ∧ (`automatically_jump` ∨ ¬cron), unit at `if_true` | `skip_true` | jump to `if_true` |
| 9 | TRUE ∧ (`automatically_jump` ∨ ¬cron), no unit at `if_true` | `error_opencpu_r` | halt |
| 10 | FALSE ∧ (`automatically_go_on` ∨ ¬cron) | `skip_false` | continue to `next(p)` |
| 11 | cron ∧ flag of the chosen arm = 0 | `waiting_deprecated` | halt until a participant visit re-evaluates |

- R-SKIP-1. Rows 8, 10. `[T:C01,C02,C03,C04,C41,C45] [P:skip]`
- R-SKIP-2. A jump creates a new `u` at the target (loop pass). `[T:C02,C44]`
- R-SKIP-3. Rows 1-4: halt = `{wait_opencpu, check_failed}` → queued `TO_EXECUTE` at
  `now + backoff`, state `WAITING_TIMER`; the participant sees an empty page. `[T:C05,C07] [P:skip]`
- R-SKIP-4. PHP truthiness applies to every value that is not TRUE/FALSE/number/date
  string: the strings `"FALSE"`, `"no"`, `"NA"` are TRUE; `"0"`, `""` are FALSE. Numeric
  `NA` arrives as the string `"NA"` (R-RVAL-2) and therefore **jumps** instead of halting.
  `[T:C06,C10] [P:skip]`
- R-SKIP-5. Rows 5-6 (computed jumps, since v1.8.0): `1` and `0` keep boolean meaning;
  `1.5` rounds to 2 and becomes a jump target. A bare `shuffle$group` or `nrow(x)` as a
  condition is a computed jump. `[T:C08,C09,C44] [P:skip]`
- R-SKIP-6. Row 9 (since v1.5). `[T:C11] [P:skip]`
- R-SKIP-7. Row 11: `automatically_jump`/`automatically_go_on` = 0 only matter for queue
  cascades; participant requests always route. Deprecated. `[T:C12]`

### 5.5 Shuffle

- R-SHUFFLE-1. Draws `mt_rand(1, groups)`, stores `(u.id, U.id, group, created)` in
  `shuffle`, result `group_N`, `{end_session, move_on}`. Re-executing the same `u` keeps
  the draw; every new pass (new `u`) draws again. `[T:C01,C20]`

### 5.6 Email

- R-EMAIL-1. Idempotent per `u` (key `email:{u.id}:{U.id}`); a loop pass is a new `u` and
  sends again. `cron_only` ∧ ¬cron → ends without sending (`email_skipped_user_active`),
  not deferred. Participant opted out → `email_skipped_user_disabled`, continue.
  `[T:C34,C42] [S:Email.php:586-655]`
- R-EMAIL-2. With the mail queue (default): enqueue and continue immediately
  (`email_queued`); delivery and its failure (`email_gave_up` after the TTL) happen later
  and never block the run. Synchronous mode or a pre-send failure (no recipient, invalid
  address, rate limit, knit error) → blocks with `content` = generic participant message
  and a flat 10-min retry with no cap (`no_recipient` etc., state `WAITING_TIMER`).
  `[T:C33,C35] [S:Email.php:201-365; RunUnit.php:977-983]`
- R-EMAIL-3. Recipient: `recipient_field` evaluated as R; empty → newest answer to any
  `email` item of σ. `[T:C33] [S:RunSession.php:1093-1116]`

### 5.7 PushMessage

- R-PUSH-1. Every exit → `{end_session, move_on}` (never blocks, never retried at unit
  level); at most once per `u` (claim key `push:{u.id}`). Results `sent`,
  `no_subscription`, `message_parse_failed`, `title_parse_failed`, `error`.
  `[T:C36] [S:PushMessage.php:114-284]`

### 5.8 External

- R-EXT-1. `api_end = 0`, web: `{end_session, redirect}` → `u` ended
  (`external_redirect`), position advanced, next `u` created but **not executed**
  (`PENDING`), browser redirected; the next visit executes it. Shortcodes
  (`{{login_code}}`, `{{login_link}}`) are expanded in the address. `[T:C21]`
- R-EXT-2. `api_end = 1`: not ended (`external_wait_for_api`); with `expire_after > 0`
  the deadline is queued `TO_END` (`WAITING_USER`), the External stays current, and at the
  deadline the queue expires it and moves on. With `expire_after = 0` the position
  advances while the External `u` stays live. Ending via API does not move on.
  `[T:C22,C29]`
- R-EXT-3. Under cron an External never redirects or ends; it queues its deadline and
  stops the cascade. An address that does not start with `http` is R: FALSE → continue;
  `http…` string → redirect; other values → continue (`external_compute`); error → halt
  with flat 10-min retry (`error_opencpu`, `queued = 1`), the R side effect re-runs on
  each retry. `[T:C30,C31,C32] [S:External.php:148-231]`

### 5.9 Page (Stop Point)

- R-PAGE-1. Web: `{content, end_session, end_run_session}` → `u` ended (`ended`), σ ended,
  body shown; later visits re-render it. `[T:C01]`
- R-PAGE-2. Cron: `wait_user`; neither `u` nor σ ends until the participant visits.
  Reaching the end in a queue cascade therefore leaves σ open. `[T:C01,C42]`
- R-PAGE-3. Knit failure → `wait_opencpu` (blank page, admin notified). `[S:Page.php:156-166]`

## 6. R Interface

- R-DATA-1. `getRunData(code)`: a survey of the run whose name occurs as a word in the
  code is provided as a data frame of the same name, with all of σ's rows (all
  iterations, unfinished rows included, ordered by creation) and only the columns whose
  names occur in the code (plus scale stems); no column matched → `formr_dummy`.
  `[P:data,runs] [T:C02,C41,C44]`
- R-DATA-2. Pseudo-tables, same rule: `survey_run_sessions`, `survey_unit_sessions`
  (`created, ended, expired, unit_id, position, type`), `externals`,
  `survey_items_display`, `survey_email_log`, `shuffle` (`unit_id, created, group`),
  `survey_users`. `[T:C20] [P:data] [S:Functions.php:3106-3117]`
- R-DATA-3. Inside a survey, bare item names = `with(tail(this survey, 1), …)`; outside,
  `survey$item` is required. Values are computed when a page is built, from saved
  answers only (execution boundary). `[P:data,boundary]`
- R-DATA-4. Data of other participants only via the API (`formr_api_authenticate()`).
  `[P:scope]`
- R-RVAL-1. R values cross into PHP via OpenCPU JSON, then only element `[0]` is kept: a
  vector is silently reduced to its first element. `[P:skip] [S:OpenCPU.php:494-513]`
- R-RVAL-2. Encodings: logical `NA` → `null`; numeric `NA`, `NaN`, `Inf` → strings
  `"NA"`, `"NaN"`, `"Inf"`; `logical(0)`/`NULL` → `[]`; dates and POSIXct → strings
  without time zone. `[T:C06] [S:probed OpenCPU identity/json]`
- R-RVAL-3. Shortcut: code of the form `name$column` on a single row skips OpenCPU and
  returns the raw database value (DB `NULL` → `null`, integers as int). `[S:Functions.php:1886-1899]`
- R-RVAL-4. Robust condition form: `isTRUE(<scalar logical expression>)`, or wrap as
  `as.logical({ … })`, which turns numeric NA into logical NA (halt) instead of a jump.
  `[P:skip]`

## 7. Time and the Queue

- R-QUEUE-1. Deadlines are stored on `u` (`expires`, `queued`) whenever a unit is
  executed, by web or queue, also for runs with `cron_active = 0`; only runs with
  `cron_active = 1` are processed by the daemon. Without cron, every deadline is acted on
  only at the participant's next visit. `[T:C01,C39,C43] [P:expiry,pause]`
- R-QUEUE-2. `queued = 2` (TO_END): at `expires` the queue revalidates the deadline;
  if due, Survey/External are expired, others ended, then `moveOn` under cron.
  `queued = 1` (TO_EXECUTE): at `expires` the unit is executed normally (retries,
  re-checks). `[T:C01,C16,C17,C22]`
- R-QUEUE-3. The daemon polls every ~5 s (15 s when idle) and processes rows in random
  order; sub-minute timing across participants is not guaranteed. `[S:Queue.php:61-105]`
- R-QUEUE-4. Every web render of a Survey or Pause re-arms its deadline from the current
  data (sliding inactivity windows). A Pause deadline, once armed, is frozen. `[P:expiry,pause]`

## 8. Derived Properties and Design-Time Checks

Checks D1-D6, D8, D11-D14 and D16 are implemented in formr-mcp `analyze_run` (D2 predates this spec)
(warnings citing the rule; `tests/test_run_semantics.py` there). The others need judgment
and are guidance in the formr skill.

A run is a control-flow graph `G` over positions: edges `p → next(p)` for every unit
except Page, plus `p → if_true` for skips, `p → body` for Wait, and unknown targets for
computed skips. Checks an analyzer can apply (each follows from the rules cited):

| Id | Check | Severity | Rules |
|---|---|---|---|
| D1 | Last unit is not a Page: participants end silently | warn | R-MOVE-2 |
| D2 | `if_true` (or Wait `body`) has no unit at that position: halt | error | R-SKIP-6, R-MOVE-1 |
| D3 | A cycle without a blocking unit (Survey, Pause/Wait with time, External): executes up to the ceiling each request | error | R-EXEC-3 |
| D4 | More than 11 consecutive automated units: participants stop mid-run until the next visit | warn | R-EXEC-3 |
| D5 | Survey inside a timed loop without `expire_invitation_after`: an ignored invitation blocks the loop forever | error | R-SURVEY-3 |
| D6 | Survey with only `expire_invitation_after` in a loop: a started-then-abandoned prompt blocks forever (needs Y or Z) | warn | R-SURVEY-3 |
| D7 | Skip condition can return NA: not wrapped in `isTRUE()`, `%in%`, or `as.logical({})`, and references an optional item or a survey possibly not reached | warn | R-SKIP-3/4, R-RVAL-2 |
| D8 | Skip condition is a bare number-valued expression (`nrow(x)`, `shuffle$group`, `sum(...)`): computed jump | error | R-SKIP-5 |
| D9 | Skip condition references `survey$item` with several rows without an aggregator (`last`, `tail`, `any`, …): first row decides | warn | R-RVAL-1 |
| D10 | Loop counter `nrow(survey)` where incomplete rows are possible: counts invitations, not completions | info | R-DATA-1 |
| D11 | Wait reachable from a Survey through automated units only (directly, or as a SkipBackward target): jumps to `body` at once | warn | R-WAIT-1 |
| D12 | `automatically_jump`/`automatically_go_on` = 0: deprecated, waits for a visit after queue cascades | warn | R-SKIP-7 |
| D13 | Pause/Wait/Survey deadlines with `cron_active = 0` | warn | R-QUEUE-1 |
| D14 | Pause with `wait_minutes` and `wait_until_time`: time ignored | warn | R-PAUSE-1 |
| D15 | Pause `relative_to` used to wait for other participants: re-check delay up to 6 hr | info | R-BACKOFF-1 |
| D16 | Email with `cron_only` reachable from a Survey through automated units only: never sent there | warn | R-EMAIL-1 |
| D17 | Two placements of the same survey with intended different expiry settings | error | R-STRUCT-2 |
| D18 | Run has a service message page and is toggled private while running | error | R-ACCESS-2 |

Liveness, informally: a participant at position `p` makes progress without own action
only if `cron_active = 1` and the unit at `p` has a queued deadline (Pause, Wait under
cron, Survey/External with expiry) or is a halted unit whose condition later changes.
Every other blocking state (Survey without expiry, Page under cron, halted skip with a
constant error, External `api_end` without `expire_after`) requires a participant visit,
an admin action, or an API call.

## 9. Conformance

[`run-semantics.cases.json`](run-semantics.cases.json) holds 47 cases (C01-C47) in a small
DSL (units in run.json attribute names; steps `visit`, `submit`, `age`, `tick`, `api`,
`set_run`, `service_message`; snapshot expectations).

**Reference simulator.** `scripts/run_semantics_sim.py` (website repo, Python standard
library plus the local R with jsonlite) is this document in executable form: it models
§2-§7 and runs the same cases offline in a few seconds, evaluating R in real R and
encoding results as formr's OpenCPU call does (R-RVAL-1/2). It conforms if it reproduces
every `expect`. Cases C41-C47 are *held out*: their expectations were produced by the
simulator before they were first run on the engine, and the engine then matched all of
them (126 checks), including a queue cascade that sends a `cron_only` email, a survey
expiring on a participant visit, a computed-jump loop, and the corrected ESM loop. Use
the simulator to predict where a participant will be after a sequence of events; confirm
anything decision-relevant on the engine (`scripts/probe_run_semantics.sh` with a new
case). Like any model, it covers only what the cases cover: units, events, and settings
outside the cases (time-of-day pauses, paged survey edge cases, Email in synchronous
mode, push delivery, concurrency) are not modelled or only approximately. Last full run: 2026-12-06, formr v1.15.0 (3a7e07cc3), all cases passed.

Not covered by conformance cases (source only): Email in synchronous mode and actual
delivery, PushMessage with a subscription, the admin-area buttons (they call the same
`forceTo`/`forceMoveOn` as the API), reminders, the stall sweep, locking and concurrency,
time-of-day pauses (covered by the pause probe instead).
