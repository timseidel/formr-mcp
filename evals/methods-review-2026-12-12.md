# Review: agents rebuilding published studies (2026-12-12)

Twelve Claude Sonnet agents rebuilt three published designs in formr from their Methods
(`evals/tasks/methods-*`): Eisele et al. 2022 (6 conditions, semi-random prompts, 90 s
start), a 14-day stress EMA (morning/evening at chosen times, stress button, follow-up 60 min
later), and the formr paper's 70-day diary (pay or lottery, random item blocks, social-network
loop, feedback plots). Six with the toolkit, six without (isolated from this repo). They were
stopped after 45-75 min; two had finished. Six reviewers then read every transcript and
built run, checked suspicions against formr's source (v1.16.1) and probed the sandbox. Full
reports: `evals/task-runs/review-20261212/` (gitignored).

## What went wrong, by kind

**Silent engine mismatches** (the agent's intent and formr's behaviour differ, no error):

- `{{login_link}}` in a Pause body or survey label stays literal; inside an External's R
  code it is an opaque token (only Email, External address, Page fill placeholders).
- Re-uploading a structure keeps an existing survey's settings: four agents' expiry
  changes never took effect, and two "passed" timing tests that tested nothing.
- Array `choices` are stored with the values 0, 1, ...; a range slider then shows its
  labels on the wrong side (all 10 VAS items of one study).
- An item `value` of `08:00` is R (`8:0`), the time picker shows empty.
- A survey with calculate/random items counts as "started" when merely opened (they are
  saved > 2 s after the entry is created): with a start window and no grace/inactivity
  limit, such an entry never expires and the participant gets no further prompts; with an
  inactivity limit of 10 min, a 2-hour window shrinks to 10 min.
- Times returned by R lose their time zone and are read in the server's zone.
- A "thank you" Pause page left open reloads itself when the run moves on; that reload is
  the participant's visit, so a hub Wait jumps to its body (the stress report opens by
  itself).
- formr stores posted values of items that were not on the page.

**Broken logic** (each confirmed on the engine): overdue prompts skipped one loop pass at a
time until the 11-unit ceiling stalls the session; backlog prompts opening back to back and
counting as answered; a consent skip placed after the demographics (decliners still enter
their data); an SMS External that swallows every error; the reward page counting skipped
prompts.

**Unreported deviations**: stress button usable from the intake day; follow-ups dropped
inside another window; a pilot build (8 days, 2-minute windows) left on the server.

**Data protection**: two without-agents created real (non-test) sessions to probe the engine
(10 and 16) and left them; one edited them as database root. Several agents (both
conditions) queried the sandbox database directly, including other runs' email logs. With-
agents pulled test data only.

## Toolkit problems found, and what changed

| Problem | Fix |
|---|---|
| Scenario runner posted disabled placeholders of showif-hidden items, formr refused the page, the runner logged success (cost two agents 6-25 min, led to wrong workarounds) | never post disabled inputs; a refused page is detected by the missing redirect and fails with formr's reason per item; items not on the page fail the step (`db4426c`, `9519150`) |
| Upload kept old survey settings silently | the upload PATCHes changed survey settings (new scope `survey:write`) or names the ones still old (`8cf68b1`) |
| `custom_r: ""` in an exported run.json wiped the server's custom_r on upload; the skill recommended `update_run_settings` | an upload never blanks a non-empty text setting; `update_run_settings` writes run.json too (`25eef96`) |
| Placeholders where formr doesn't fill them | `analyze_run` warning + skill rule (`000b52d`, `25eef96`) |
| Array choices taught as "values = labels" | refused before upload, skill corrected (`25eef96`) |
| Unquoted time/date values | `analyze_run` warning, `r.md` (`25eef96`) |
| R syntax check: `R -e` dropped a level of backslashes (34 false errors) | parse from files, one R process (`3d01264`) |
| Reference checker: chunk locals, function parameters, `pkg::obj$x` | fixed (`3d01264`) |
| Flow graph: a constant-TRUE skip fell through (false R-WAIT-1 / R-EMAIL-1 warnings in 4 runs) | no fall-through; computed jumps have unknown targets (`db4426c`) |
| R-SURVEY-3 warning understated ("submits one page") | names the opened-with-calculate case (`9519150`) |
| `skip_wait` docs wrong for a Pause before a Wait | corrected (`1f3f15d`) |

## Still open

- **Website repo (run-semantics spec, patterns):** R-SURVEY-3 "started" with
  calculate/random items (both directions); R-SURVEY-4 (a calculate-only survey reached by
  the queue completes); R-EXT-3 wording (an R External returning FALSE moves on under the
  queue); `pwa-esm` pitfalls (overdue prompts reached in the participant's own request;
  an open Pause page reloading into the hub Wait).
- **formr upstream:** a structure import whose survey fails rolls back the outer
  transaction too (nested transactions are a no-op): earlier units are lost, later ones
  committed, and a later import can report success with stale units left. Survey settings
  ignored on re-import (by design?) deserve an API warning.
- **Evals:** all trials share one formr account, so a without-agent can read other trials'
  runs through the API (one read up to 40). Use a separate account per condition. The
  repair-task batch and every with/without comparison before today are void as comparisons
  (`evals/README.md`).
- Scenario runner can't drive legacy custom paging (`use_paging`, forms with `action=""`);
  `analyze_run` already flags `use_paging` as an error.
