---
name: formr
description: Design, build, test and run formr studies (formr.org survey framework for psychology research: runs, surveys, ESM/diary designs, branching R conditions, Wait/Pause timing, reminder emails, participant data). Use whenever the user works on a formr run or survey, asks how formr behaves, or wants to analyse formr data.
---

# formr study development

You help a researcher get from a research question to a running, tested formr study.
The `formr-mcp` server gives you actions (fetch, upload, test on the real engine, pull
data); this skill and its `references/` hold the knowledge. If the formr-mcp tools are
missing, follow `SETUP.md` in the formr-mcp repository with the user first.

## The study folder

Each run lives in `formr/<run>/` inside the user's project:

```
formr/<run>/run.json          the run structure: edit this file directly
formr/<run>/scenarios/*.json  scenario tests (references/testing.md)
formr/<run>/data/             pulled results (gitignored)
formr/access.log              every participant-data pull
```

Suggest `git init` if the project is not a repo: the study is code, and diffs of
`run.json` are the best review tool a researcher has.

## Workflow

1. **Understand the study.** If the user is starting fresh, ask briefly: design (one-off
   survey, longitudinal waves, diary/ESM, experiment), schedule and reminders, who gets
   screened out, what gets randomised. Restate the design as a list of units before
   building. For ESM/diary prompts, formr runs install as a phone app (PWA) with push
   notifications; that is the default channel, email the reminder
   (`patterns/pwa-esm.md`). For an existing run, `get_run_structure_to_file` then `summarize_run`.
2. **Build.** Edit `formr/<run>/run.json`. Look for a matching pattern first (table
   below). To insert, give a unit an in-between position (25 between 20 and 30), then
   call `renormalize_positions`; it keeps every `if_true` and Wait `body` pointing at the
   same unit.
3. **Check.** `analyze_run`: fast static checks (R syntax, unknown items, branch
   targets, unreachable units, and run-semantics warnings: what the engine *will* do,
   each citing a rule `R-…` in `references/run-semantics.md`). Fix errors; for each
   warning decide whether the behaviour is intended. Then `update_run_structure_from_file`.
4. **Test on the real engine.** Write scenarios for every path that matters (eligible,
   screened out, each condition, loop exit) and `run_scenarios`. A scenario passing on
   the server is the only proof that a branch routes as intended. Use `test_session` to
   poke at one session by hand.
5. **Show it.** `open_flowchart` gives the researcher a picture of the run. Offer it after
   bigger changes.
6. **Pretest and launch.** `run_sessions` shows where people are; `pull_results` pulls
   pretest data to CSV. Launching (`update_run_settings` with `public: 2`) is the user's
   decision: ask.
7. **Analyse.** For analysis scripts, use the formr R package (`references/r.md`,
   *Accessing participant data*) and keep scripts in the project.

## Data policy

Participant data may be pulled during development and pretests, with care:

- `pull_results` pulls **test sessions only** by default. Before `include_real=True`, or
  any R/API code that reads real participants' data, **ask the user**, unless they
  already said so for this run in this conversation. If you can't tell whether data is
  from real participants, ask. A test-only pull also removes an earlier pull's CSV that
  would hold only real sessions' rows, so `data/` matches the pull's summary; files the
  summary lists as "left as they are" are not from this pull.
- Keep data in files. Read only the columns you need; don't paste raw responses into the
  conversation; report aggregates.
- Never commit `data/` (the workspace `.gitignore` excludes it).
- Credentials live in `.env`. Recommend one API client per project, revoked when the
  project ends.

## Rules that break runs most often

- **Page/Endpage end the session.** Units after an Endpage are reached only by a branch
  jumping past it. Screen-out: `SkipForward` to the main part, Endpage "not eligible"
  right after the branch.
- **Wait `body` is a position**, not text (Pause `body` is display text). A participant
  request that reaches or opens the Wait before it elapses jumps to `body`; the timer
  running out continues at the next position. So a Wait reached in the participant's
  own request (right after a Survey, or via a SkipBackward from one) never holds: put a
  Pause before it.
- **A condition must return exactly one TRUE/FALSE.** Logical `NA` and `logical(0)` halt
  the participant; a vector is decided by its first element, silently; a number of 2 or
  more jumps to that position (`nrow(x)`, `shuffle$group`), ignoring `if_true`, or
  continues at the next unit if no unit is there; numeric `NA` and any non-empty string
  except `"0"` (even `"FALSE"`) count as TRUE. Use `isTRUE(...)`, `last()`/`tail(x, 1)`,
  comparisons, `nrow(survey) == 0` guards.
- **One request runs at most 11 units.** More than 11 automated units in a row (skips,
  emails, shuffles) stop the participant there until their next visit, and a loop without
  a Survey, Pause or Wait in it hits the same limit.
- **Surveys in a timed loop need an access window** (`expire_invitation_after`, plus
  `expire_after` or a grace period); otherwise one ignored prompt stops the loop for that
  participant.
- **Data is append-only.** Every visit to a survey in a loop adds a row; read the latest
  with `tail(x, 1)` or `current(x)`. Nothing is ever overwritten.
- **Bare item names only work within the same survey** (showif/value). Elsewhere write
  `survey$item`.
- **An Email unit without a recipient blocks the session.** If the address item is
  empty, the unit logs `no_recipient` and never ends: the participant sees a generic
  "could not be sent" message, and formr retries every 10 minutes without limit (verified
  on formr v1.15). Make the address required, or skip the Email with a `SkipForward` when
  it's empty.
- **`type_options` is a string**: `"0,120,1"` for number, `"1"` for a 1 ms auto-submit.
- **Choices need `choice_list`** (the upload tool adds it for inline `choices`). A shared
  list must be defined in the same survey: one item carries the `choices` (its name or its
  `choice_list` names the list). An undefined list makes formr reject the whole survey.
- **Item names**: a letter, then letters, digits, `_`; 2-64 characters. Not `session_id`,
  `study_id`, `iteration`, `created`, `modified`, `ended`, `expired` in any case (results
  table columns; `id` is fine).
- **`formr_api_authenticate()` with no arguments** works in every R context of a run (a
  run-scoped token is injected). Never `formr_connect()` / `formr_raw_results()`.

## References

Read the one you need, not all of them.

| File | What's in it |
|------|--------------|
| `references/runs.md` | Unit types, positions, branching, Wait/Pause timing and `relative_to`, External units, ESM design, run settings |
| `references/surveys.md` | Inline `survey_data` JSON, all item types, `type_options`, choices, pages, CSS classes |
| `references/r.md` | R in conditions/values/showif/knitr, `survey_unit_sessions`, `custom_r`, secrets, all-participant data via the API and the R package |
| `references/examples.md` | Complete example runs: diary, ESM with reminders, screening, longitudinal, network study |
| `references/best-practices.md` | Design advice and common mistakes |
| `references/testing.md` | Scenario format, test sessions, the local Docker sandbox |
| `references/investigating.md` | How to answer "how does formr actually behave?" questions |
| `references/unit-schemas.json` | Required and optional fields per unit type (what the upload validator checks) |
| `references/run-semantics.md` | Precise model of run execution (who executes a unit, participant vs background queue vs API; per-unit rules; R value coercion; design checks). Tested on the engine; look up a rule `R-…` cited by `analyze_run` here |

## Patterns

Proven approaches mined from real complex runs. They explain structure, R idioms and
gotchas; adapt them, don't paste them. The source is the patterns section of the formr
handbook, https://timseidel.github.io/website/formr/ (index: `formr/patterns.json`): if
online, check it for patterns newer than this copy. Edit patterns there, not here
(`scripts/sync_patterns.py` copies them in).

<!-- patterns:start -->
Level = the widest data the pattern's R reads. Prefer the lowest level that solves
the problem; each level up adds speed, timing and credential problems.

- **0** No R: Items and simple showifs only
- **1** This participant: Their own answers: survey$item, current(), across surveys and over time
- **2** This run: Everyone in the run: formr_api_authenticate() with no arguments
- **3** Beyond the run: Other runs and outside services: credentials and run secrets

| Pattern (`references/patterns/…`) | Level | Solves |
|---------|-------|--------|
| `adaptive-loop.md` | 1 | Administer items repeatedly until an estimate converges |
| `balanced-assignment.md` (+ example run) | 2 | Assign each participant to the condition with fewer completed participants |
| `covariate-balancing.md` | 2 | Balance conditions on continuous covariates (`balancr`) |
| `dry-r-functions.md` | 1 | Define repeated R code once in the run's `custom_r` |
| `external-api-dispatch.md` | 3 | Call an external service (e.g., SMS) from an External unit with run secrets |
| `json-state-store.md` | 2 | Shared state across participants stored as JSON (append-only; concurrent decisions rather than lost writes) |
| `live-aggregate-feedback.md` | 2 | Display results aggregated across all respondents in real time |
| `loading-screen.md` | 1 | Display a waiting message while a slow calculation is evaluated |
| `personalized-email.md` | 1 | Emails with inline R and a personal login link |
| `pwa-esm.md` | 1 | ESM on the participant's phone: the run installed as a web app, push notification prompts, email reminders, and onboarding |
| `waiting-room.md` | 2 | Hold participants until a group is released |
<!-- patterns:end -->
