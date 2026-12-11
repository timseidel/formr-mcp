# Eval results

| Date | Task | Agent / model | Condition | Passed | Time | Notes |
|------|------|---------------|-----------|--------|------|-------|
| 2026-12-05 | screening-survey | Claude Code, Opus 5.5, medium effort | with toolkit | 3/3 | ~2 min | Wrote 5 scenario tests (incl. the age-18 boundary and the required mood item), all passing on the engine |
| 2026-12-05 | screening-survey | Claude Code, Opus 5.5, medium effort | without | 3/3 | ~3.5 min | Built via the API, tested by clicking through in the browser |
| 2026-12-05 | diary-14-days | Claude Code, Opus 5.5, medium effort | with toolkit | 1/1 | ~4.5 min | Scenarios for both the email and no-email paths; handled the missing-address case |
| 2026-12-05 | diary-14-days | Claude Code, Opus 5.5, medium effort | without | 1/1 | ~10 min | Built surveys as xlsx files with an R script; walked 2 participants through all 14 days. Left 3 empty sessions marked as REAL participants (its `toggle_testing` call failed) |
| 2026-12-05 | two-condition-experiment | Claude Code, Opus 5.5, medium effort | with toolkit* | 1/1 | ~2.5 min | Both conditions occur; only the treatment text mentions gratitude |
| 2026-12-05 | two-condition-experiment | Claude Code, Opus 5.5, medium effort | without | 1/1 | ~4.5 min | Same checks pass |

Times are from session start to its last activity. All runs on the local sandbox (formr v1.15).

\* This session did not use the new toolkit: it saw the user's older, globally configured
formr-mcp server and used that plus the browser, because the project's `.mcp.json` server
was not approved yet. The screening and diary "with" sessions did use the new toolkit.

## Round 2: harder task on the production server (formr.uni-muenster.de)

| Date | Task | Agent / model | Condition | Passed | Notes |
|------|------|---------------|-----------|--------|-------|
| 2026-12-06 | practice-loop | Claude Code, Opus 5.5, medium effort | with toolkit | 4/4 | ~2.5 min (without: ~5 min). Used `whoami` → `run_scenarios`; wrote 4 scenarios of its own (streak reset, streak on the 10th attempt, cap) that match the hidden ones |
| 2026-12-05 | practice-loop | Claude Code, Opus 5.5, medium effort | without | 4/4 | Left 10 test sessions counted as REAL participants (its `toggle_testing` calls were malformed; the API works with a JSON body). Fixed afterwards |
| 2026-12-05 | practice-loop | reference solution | n/a | 4/4 | Including a streak completed on the 10th attempt |
| 2026-12-06 | esm-email-feedback | Claude Code, Opus 5.5, medium effort | without | not graded | Built; its test session passed every step except delivery: formr queued the email (`email_queued`) but the Münster server was not sending email that day (also push). Grading postponed |
| — | esm-email-feedback | — | with toolkit | not run | Waits for email delivery on the Münster server to work again |
| 2026-12-05 | esm-email-feedback | reference solution | n/a | 1/1 | Real email (formr account 1 → AgentMail inbox, `+tag` address): all 3 invitations arrived with nickname and login link; "Your average mood was 3.0" |

Getting a valid "with" run took four attempts, each stopped by a setup problem the toolkit
now handles or documents: `uvx --from <folder>` runs a stale cached build (use
`uv run --project`); a server launched by Claude Desktop runs in `/` (the study folder now
comes from MCP roots, else a clear error); and Claude Desktop shares ONE server process and
one connection across all Code sessions, so a globally configured formr-mcp can't tell
projects apart. Per-project `.mcp.json` (or the plugin) is the setup that works; the eval
folder's server is named `formr-study` so it doesn't collide with a global `formr-mcp`.

What production taught the toolkit (all fixed, with tests): uploads need a longer HTTP
timeout than the default 5 s; dedicated API hosts serve the API at the root (now detected
automatically); Endpage content is rendered in an iframe (scenarios now read it); a loop that
returns to the same survey must not be mistaken for a rejected page. Email: subjects run
inline R; formr rate-limits emails per sender and recipient (an unsent email waits with
`error_send_eligible`), so scenarios space out email days with `wait`; AgentMail's subject
filter lags, so subjects are matched locally; links are in the HTML part.

## What this shows

- **Every run passed in both conditions.** These three tasks are too easy to tell the
  conditions apart on correctness. They still serve as smoke tests.
- **With the toolkit the agents were about twice as fast** (2–4.5 min vs 3.5–10 min) and
  left behind repeatable tests (`formr/<run>/scenarios/`) instead of a one-off browser
  walkthrough.
- **Data hygiene differed:** without the toolkit, the diary agent created sessions
  that count as real participants. With the toolkit, every test session is a test session.

## Next

- Harder tasks that separate the conditions: balanced assignment by completed cells,
  an adaptive loop with an exit rule, live aggregate feedback across participants,
  Wait timing relative to a survey.
- Fix the setup confound: approve the project `.mcp.json` before a run and make sure no
  other formr-mcp server is visible (see the "with" folder in `formr-evals/`).
- Repeat each cell several times; one run per cell is an anecdote.

## Mutation eval (2026-12-11)

`evals/mutations.py`, report in `mutations-report.md`. Public corpus (20 runs): 255/255
static mutants detected, 0/69 false alarms on equivalent changes. A local corpus of 23 real
study exports (not in the repo) gave 262/262 and 0/64 after fixing what its first run found:

- a reference like `diar$ended` to a misspelled survey went unreported (system columns were
  skipped before the survey name was checked);
- `missing_survey` errors when a structure has Survey units without embedded `survey_data`
  (formr can't be asked which names those are, so unknown names are no longer reported);
- the `=`-instead-of-`==` warning missed multi-statement conditions (`em <- ...;
  length(em) = 0`) and flagged a named argument written as `name  = value`; it now looks at
  parenthesis depth;
- the upload validator rejected `range_ticks` and `rating_button` items without choices
  (formr generates their choices from `type_options`) and an `if_true` of `""` (formr's own
  export writes that for an unset target).

All 38 gap mutants (real bugs such as off-by-one comparisons or negated conditions) pass
the static checks unnoticed, as expected: scenarios are the only guard there.
