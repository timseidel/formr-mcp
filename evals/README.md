# Evals

Does the toolkit help an agent build working formr studies? Each task is a request a
researcher might make. The agent builds the run; then **acceptance scenarios** (hidden
from the agent) are run against the uploaded run on the real engine. A task passes when
all its acceptance scenarios pass.

Compare conditions, for example:

- agent + skill + MCP (the toolkit);
- agent + MCP without the skill;
- agent with only the formr R package and the formr source (the baseline).

## Running a task

1. Use a test server (the local sandbox, `formr_dev_docker`) and a fresh project folder
   with the toolkit installed (`SETUP.md`).
2. Give the agent `tasks/<task>/prompt.md` verbatim. Let it work until it says it's done
   (note time, tool calls, and how often it asked the user something).
3. Grade:

   ```bash
   uv run python evals/grade.py <task> <run-name> --project <project-folder>
   ```

   This copies the acceptance scenarios into `<project>/formr/<run>/scenarios/eval-*.json`
   and runs them through the same code as `run_scenarios`, with the project's `.env`.
4. Record the result in `results.md` (date, agent and model, condition, pass/fail per
   scenario, notes).

Status: every task has a reference solution (`tasks/*/reference.json`) that passes its
acceptance scenarios on formr v1.15 (local sandbox, 2026-12-05). Notes per task:

- `diary-14-days`: the acceptance run gives no email address. A run whose Email unit has
  no recipient blocks forever (`no_recipient`), so solutions that don't handle the
  no-address case fail, which is intended. `skip_wait` steps over each day's Pause.
- `two-condition-experiment`: one scenario can't see randomisation. After grading, run
  `pull_results` on the agent's run and check that both conditions occur and that only the
  treatment text mentions gratitude.

## Writing a task

- `prompt.md`: the request, written like a researcher would write it. Fix the run name
  and the item names the grader needs (`age`, `consent`, …) so acceptance scenarios can
  answer them; leave everything else to the agent.
- `acceptance/*.json`: scenario files (format: `skills/formr/references/testing.md`).
  Test behaviour, not structure: "a 16-year-old sees the not-eligible page", not "unit 20
  is a SkipForward".

## Behaviour questions

A second, cheaper eval: questions about how formr behaves, answered with and without the
toolkit. Check answers against an experiment in the sandbox, not against memory.

1. A diary run loops one survey with `SkipBackward`. After three iterations, how many rows
   does that survey's results table have for the participant, and what does
   `nrow(diary)` return inside the loop condition?
2. A Pause with `relative_to` unset follows a survey the participant finished an hour ago.
   When does it end?
3. A `showif` references an item that is still `NA`. Is the item shown?
4. A Branch condition returns `NA`. What happens to the session?
5. An Email unit sits right after an Endpage. Is it sent?
