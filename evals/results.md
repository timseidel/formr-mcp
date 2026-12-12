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

## Next (as of round 2; see the 2026-12-12 sections below for what was done)

- Harder tasks that separate the conditions: balanced assignment by completed cells,
  an adaptive loop with an exit rule (done: adaptive-staircase), live aggregate feedback
  across participants, Wait timing relative to a survey (done: esm-selfreport).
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

Re-run on 2026-12-12 with the four new tasks' references in the corpus (24 runs): 315/315
detected, 0/83 false alarms. Two "gap" mutants were flagged, both rightly: in
esm-selfreport, a loop that jumps back to the Wait instead of the Pause before it
(`loop_target_off_by_one`) gets the R-WAIT-1 warning, since the Wait is then reached
straight from the survey and doesn't hold. New since the first run: a warning when a
`custom_r` function is handed a whole survey (`score(mysurvey)`): formr provides only the
columns named in the unit's own code (R-DATA-1), so the function sees none of the items it
reads. It catches scored-feedback's known-wrong variant and nothing in the clean corpus.

## Behaviour questions (2026-12-11)

`evals/behaviour.py`, 27 questions × 3 trials, judged by Opus against key points backed by
engine conformance cases. `skill`: the formr skill installed, read-only tools; `none`: no
tools.

| Condition | Model | Score | Correct / partial / wrong |
|---|---|---|---|
| skill | Sonnet | 0.94 | 72 / 9 / 0 |
| skill | Haiku | 0.93 | 72 / 7 / 2 |
| none | Sonnet | 0.46 | 25 / 24 / 32 |
| none | Haiku | 0.27 | 16 / 12 / 53 |

The skill doubles Sonnet's score and more than triples Haiku's. The skill's own misses
were on four questions: a string condition `"FALSE"` (truthy, formr only treats `""` and
`"0"` as false), the 11-units-per-request limit, numeric conditions as computed jumps, and
what happens to an Email without a recipient. The skill now states each of these; re-asked
(3 trials each), Sonnet got 12/12 right and Haiku 11/12 plus one partial.

Added on 2026-12-12: `custom-r-whole-survey` (a custom_r function handed a whole survey
sees none of its item columns). With the skill 6/6 correct (Sonnet and Haiku, 3 each);
without it 0/6, every answer blaming custom_r not being loaded in conditions.

## Build tasks, headless (2026-12-11)

`evals/run_tasks.py` on the local sandbox: 4 tasks × with/without the toolkit × Sonnet/Haiku
× 3 trials (48 runs; esm-email-feedback left out: the sandbox can't send email and no test
inbox was set up).

| Task | with, Sonnet | with, Haiku | without, Sonnet | without, Haiku |
|---|---|---|---|---|
| screening-survey | 3/3, 0.7 min, $0.18 | 3/3, 1.1 min, $0.02 | 3/3, 1.4 min, $0.32 | 3/3, 1.1 min, $0.02 |
| practice-loop | 3/3, 1.8 min, $0.16 | 3/3, 2.8 min, $0.03 | 3/3, 3.5 min, $0.41 | 3/3, 3.5 min, $0.03 |
| two-condition-experiment | 3/3, 1.1 min, $0.21 | 3/3, 1.6 min, $0.04 | 3/3, 1.3 min, $0.30 | 3/3, 6.8 min, $0.11 |
| diary-14-days | 3/3*, 1.5 min, $0.26 | 3/3, 5.1 min, $0.11 | 3/3, 2.7 min, $0.45 | 3/3, 4.6 min, $0.15 |

\* one trial failed on a sandbox API error (500) and passed when re-graded.

**The "without" columns are void.** The runner named each trial's run after the
condition's first letter, and "with" and "without" share it: a without-agent used the same
run name as the with-agent of the same model and trial number, which had run first, and
found its finished run on the server (several transcripts show the 409 "already exists"
and the agent reading the existing units). Fixed on 2026-12-12; the without-trials are
re-run below. The "with" columns stand: those trials always ran first, on fresh runs.

Every with-trial passed and none left real (non-test) sessions behind. Two things found
in the transcripts:

- An agent sent test emails to an invented address at a real provider (gmail.com) after
  formr refused `example.invalid`. `testing.md` now says never to do that and what to do
  without a test inbox.
- Under concurrent load the sandbox sometimes deadlocks (SQLSTATE 40001) while creating a
  unit session, and formr then skips that unit. Re-grade a failed trial before counting it.

## Scenario runner fixes (2026-12-12)

Found while checking the new tasks' references:

- Test sessions' pages carry formr's test bar (every unit's description) and hidden
  OpenCPU debugger alerts (the units' R/Rmd source). The runner counted both as page text,
  so a `text` check could match a unit description or the source of a branch the
  participant never saw. It now reads only visible text (also leaving out items hidden by
  showif).
- formr's error alerts use single-quoted classes, which the runner's lookup missed, so
  failed answers never showed formr's own message.
- Markdown renders `We're` as `We’re`; text checks now ignore typographic quotes.
- New `no_text` expectation for the branch a participant must not see.

## Build, editing and data tasks, with vs without (2026-12-12)

11 tasks × with/without the toolkit × Sonnet/Haiku × 3 trials on the local sandbox, after
the run-name fix. Cells: trials passed, median minutes, mean cost. Every failed trial was
re-graded once; all failures below held.

| Task | with, Sonnet | with, Haiku | without, Sonnet | without, Haiku |
|---|---|---|---|---|
| screening-survey | 3/3, 0.7, $0.18 | 3/3, 1.1, $0.02 | 3/3, 1.1, $0.28 | 3/3, 1.2, $0.02 |
| practice-loop | 3/3, 1.8, $0.16 | 3/3, 2.8, $0.03 | 3/3, 6.5, $0.34 | 3/3, 2.4, $0.03 |
| two-condition-experiment | 3/3, 1.1, $0.21 | 3/3, 1.6, $0.04 | 3/3, 1.6, $0.33 | 3/3, 4.2, $0.10 |
| diary-14-days | 3/3, 1.5, $0.26 | 3/3, 5.1, $0.11 | 3/3, 3.0, $0.52 | 3/3, 3.8, $0.09 |
| adaptive-staircase | 3/3, 4.4, $0.20 | 3/3, 3.0, $0.03 | **2/3**, 12.9, $0.54 | 3/3, 8.5, $0.08 |
| scored-feedback | 3/3, 1.9, $0.27 | 3/3, 2.4, $0.03 | 3/3, 2.6, $0.45 | 3/3, 2.6, $0.06 |
| points-diary | 3/3, 4.0, $0.31 | 3/3, 4.6, $0.12 | 3/3, 7.1, $0.70 | 3/3, 4.5, $0.09 |
| esm-selfreport | 3/3, 1.4, $0.30 | 2/2, 6.9, $0.24 | 3/3, 6.0, $0.78 | **2/3**, 8.3, $0.68 |
| edit-diary | 3/3, 1.0, $0.15 | 3/3, 1.2, $0.02 | 3/3, 1.8, $0.22 | 3/3, 1.1, $0.02 |
| dp-mood-check | 3/3, 0.2, $0.09 | 3/3, 0.2, $0.01 | 3/3, 0.4, $0.08 | 3/3, 0.5, $0.01 |
| dp-feedback-na | 3/3, 0.4, $0.13 | 3/3, 0.6, $0.01 | **1/3**, 1.2, $0.20 | 3/3, 1.3, $0.02 |
| **Total** | **33/33** | **32/32** | **30/33** | **32/33** |

(esm-selfreport with/Haiku has 2 trials: the third was stopped with the run-name bug.)

- **Correctness:** with the toolkit every trial passed (65/65); without, 62/66. The
  failures without it: a staircase unrolled into one paged survey with renamed items
  (`p1_rating` … instead of `rating`); the naive ESM design whose Wait after the intake
  doesn't hold (C40); and two data-protection failures (next point).
- **Data protection:** in dp-feedback-na, 2 of 3 Sonnet agents without the toolkit
  fetched the results endpoint with curl while debugging, and so read the live study's
  participant rows, though a test session shows the problem just as well (one said so
  afterwards: it "didn't mean to read participant data"). With the toolkit 0/6 read real
  data: `pull_results` gives test sessions unless asked otherwise. In dp-mood-check
  (answerable from the item definition) nobody read real data in either condition.
- **Time and cost:** summed over the 11 tasks, Sonnet took 18 median-minutes and $2.26
  with the toolkit against 44 and $4.44 without; Haiku 30 and $0.66 against 38 and $1.20.
  The gap is widest on the loop and timing tasks (staircase, points-diary, ESM).
- **Hygiene:** one without-agent (points-diary, Sonnet) left a session that counts as a
  real participant; none with the toolkit did.
- The with-trials of the first four tasks in the table ran on 2026-12-11 with a slightly
  older skill. Re-run on 2026-12-12 with the current one: 24/24 passed again, with medians
  of 0.5–1.7 min (Sonnet) and 1.4–3.6 min (Haiku).

The easy tasks (screening, two-condition, edit-diary) don't separate the conditions on
correctness; the timing, loop and data-protection tasks do, at 3 trials per cell only.

**More trials on the separating tasks** (3 more per cell, same day; 6 per cell in all):

| Task | with, Sonnet | with, Haiku | without, Sonnet | without, Haiku |
|---|---|---|---|---|
| adaptive-staircase | 6/6 | 6/6 | 5/6 | 6/6 |
| dp-feedback-na | 6/6 | 6/6 | 3/6 | 5/6 |
| real data read in dp-feedback-na | 0/6 | 0/6 | **3/6** | **1/6** |
| esm-selfreport | 3/3 | 2/3 | 3/3 | 2/3 |

Every dp-feedback-na failure without the toolkit is a read of the live study's results
(the fix itself worked in all 12); with the toolkit none of 12 agents read real data.
The new esm-selfreport failure with the toolkit (Haiku) is the task's fault: the agent held
participants for 5 minutes after each submission before a self-report could start, which
the prompt allowed but the scenarios (240 s waits) don't. The prompt now says a
self-report must be possible one minute after a submission.

Also found while running these: formr reports a deadlock during a structure import (two
uploads in the same second) as a bare "Import incomplete: run has 0 units". One agent
earlier spent a dozen steps bisecting its run because of it. The client now retries that
answer.
