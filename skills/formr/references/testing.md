# Testing runs

Static checks (`analyze_run`) catch typos. Only the formr engine itself can tell you how a
run behaves, so test there.

## Scenario tests

A scenario walks a **new test session** through the uploaded run, like a participant,
and checks where it ends up. Put scenarios in `formr/<run>/scenarios/<name>.json` and run
them with `run_scenarios(run)` or `run_scenarios(run, scenario="<name>")`. Results of the
last run are in `scenarios/.last-run.json`.

```json
{
  "description": "under-18s are screened out",
  "steps": [
    {"expect": {"position": 10, "unit_type": "Survey"}},
    {"answer": {"age": 16, "consent": 1}},
    {"expect": {"position": 50, "text": "Not eligible"}}
  ]
}
```

Steps run in order; each has one key:

| Step | Does |
|------|------|
| `{"answer": {"item": value, ...}}` | Submits the current survey page like a browser. Multi-select: a list. Visible items you leave out are sent empty; items hidden by their showif are not sent (a browser disables them). If formr refuses the page, the scenario fails with formr's reason per item. One `answer` per page: an item that is not on the current page fails the step (formr would store it). Never answer items a participant can't see to make a page pass: find out why formr refused it. Scenarios don't run the page's JavaScript, so a same-page showif is not evaluated as in a browser: formr re-checks showifs on submit and shows a newly visible required item on the next page. Pages that contain none of the given items (instructions, pages with only hidden calculations that a browser would auto-submit) are submitted as they are first, up to 5. |
| `{"visit": true}` | Opens the participant page; this runs the engine, like a reload. |
| `{"move_to": 30}` | Forces the session to a position, then visits. Good for starting mid-run. The unit left behind is ended as `manual_admin_push` (a survey there is **not** marked complete); the visit executes the target. |
| `{"execute": true}` | Runs the engine through the API without a page view, **as the participant would**: a Wait jumps to its `body`, a Stop Point ends the session. It does not behave like the background queue. |
| `{"advance": true}` | Ends the current unit as `moved` and moves on (the admin "next" button); the cascade after it runs as a participant request. A survey skipped this way is **not** completed (its row has no `ended`). Use it to get past a Pause/Wait without waiting. Because the cascade is a participant request, advancing past a Pause that is followed by a Wait lands on the Wait's `body`, not after it: to see that Wait hold, let the real queue reach it with a `wait` step (on a server whose queue runs). |
| `{"skip_wait": true}` | Advances past Pause/Wait units (repeated `advance`) until the session is somewhere else. A Wait the session is **at** continues at the **next** position, like its timer expiring. But the cascade after each advance is a participant request, so skipping a Pause that is followed by a Wait lands on that Wait's `body` (R-WAIT-1), not after it; to get to the next ping or day in such a loop, use `move_to` with its position. Use it for "the next day" in diaries; it doesn't skip Emails, so a stuck Email still shows up. At any other unit (a Survey, a Page) it does nothing; use `advance` to leave a survey unanswered. |
| `{"expect_email": {"to": "…@agentmail.to", "subject": "Day 1", "body": "Anna", "within": 180}}` | Waits until an email to that address arrives (sent since the scenario started) with `subject` in its subject and `body` in its text. Needs an AgentMail inbox and its key as `AGENTMAIL_API_KEY` in `.env`. `name+tag@agentmail.to` addresses keep scenarios apart. |
| `{"wait": 70}` | Pauses the scenario (up to 300 s). formr rate-limits emails per sender and recipient (for test sessions by default 3 a minute and 10 an hour), so space out email "days". |
| `{"expect": {...}}` | Checks `position`, `unit_type` (`Survey`, `Page`, `Pause`, …), `ended` (true/false), `text` (must appear on the participant page) and/or `no_text` (must not: use it for the branch a participant must not see, e.g. `{"no_text": "High stress"}`). Only visible text counts: items hidden by their showif don't. |

What to cover:

- each branch in both directions (eligible / screened out, each condition);
- each loop: one iteration in, then the exit condition;
- every Endpage text the participant should see;
- an item with `showif`: answer so it is hidden and so it is shown.

Limits: time-based units (Pause/Wait until tomorrow, cron-driven reminders) don't elapse
during a scenario. Step over them with `advance`, or test the timing in the local sandbox.
Scenarios never run as the background queue, so queue-only behaviour does not show up in
them: a Stop Point reached by the queue that waits for the visit, a `cron_only` Email that
is only sent by the queue, a Wait that holds. `references/run-semantics.md` says which
context does what.
Emails are sent for real from test sessions too (testing only changes rate limits). Never
use real people's addresses in scenarios, and never invent one at a real mail provider
(`…@gmail.com`, a university domain, …): someone may own it. formr refuses domains
without a mail server (`example.invalid`), so without an inbox you control you cannot test
delivery: test the no-address path, check that the email was queued (`history`), and ask
the user for a test inbox. To test delivery, use an AgentMail inbox you control with
`expect_email`.

Scenario sessions are marked as test sessions in formr. They show up in `run_sessions`
as "test" and are what `pull_results` pulls by default.

## One session by hand

`test_session(run, "create")` returns a code and a participant link the user can open in a
browser. Then `status`, `move_to` (position), `execute`, `advance`, `history` (every unit
the session went through, with iteration, expiry and result). It refuses to touch
non-test sessions.

## The local sandbox

The formr dev setup (https://github.com/rubenarslan/formr_dev_docker) runs a complete
formr (web app, database, OpenCPU, cron) on the user's machine. Point a second `.env` at it
(`FORMR_BASE_URL=http://localhost`) and you can:

- upload the run and run the same scenarios there, without touching the real server;
- read the database directly for questions the API can't answer (what exactly got
  stored, `survey_unit_sessions` rows, expiry times): `docker exec formr_db mysql …`;
- trigger the cron or change the clock to test Pause/Wait and reminders.

The sandbox's R packages and settings can differ from the production server, so confirm
important results with a scenario on the real server too.
