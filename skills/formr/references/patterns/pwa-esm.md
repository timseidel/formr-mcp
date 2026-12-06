# ESM with the run as a phone app (PWA) and push notifications

_Last verified on the formr engine: 2026-12-06, formr 3a7e07c (2026-12-06)._

**Problem:** Prompt participants several times a day on their phone, the way ESM apps do,
without an app store app.

**When to use:** any ESM, diary or event-contingent design where prompts should reach the
phone directly. This is the default for formr ESM studies; email-only prompts are the
fallback, SMS (`external-api-dispatch.md`) the exception.

## What formr provides

Every formr run can be installed to the phone's home screen as a web app (PWA). The
installed app receives push notifications, like a native app. The pieces:

| Piece | What it does |
|-------|--------------|
| `request_phone` item | Detects phone vs computer; on a computer shows a QR code to continue on the phone. Stores `is_phone`, `is_desktop`, `qr_scanned`, `not_checked`. |
| `add_to_home_screen` item | Install button / guide. Stores e.g. `added`, `already_added`, `not_added`, `declined`. Needs `choices` (the button label). |
| `push_notification` item | Asks for notification permission. Stores the **subscription JSON**, or why there is none: `not_requested`, `permission_denied`, `ios_install_required`, `not_supported`, `invalid_config`, `expired`, … Needs `choices`. Required → only a subscription lets the participant continue. |
| `request_cookie` item | Functional-cookie consent, which keeps the session in the installed app. |
| `PushMessage` unit | Sends a notification to the participant's newest subscription. Tapping it opens the run with the participant's code. |

## One manual step: generate the manifest

The API cannot do this. Before anyone tests on a phone, the user opens the run in the
formr admin → run settings → the PWA/manifest section and clicks **Generate manifest**
(uploading app icons there generates it too). That creates the run's push keys.
Without it the push item stores `invalid_config` and every PushMessage ends with
`error` "VAPID keys not found for run". The manifest also sets the app's name and icon;
a pilot run with its own name installs as a separate app.

## Structure

What a production study does:

| Unit | Purpose |
|------|---------|
| Survey: consent, then **Email with `{{login_link}}`** | The personal link is the way back in if the tab is lost while switching browser or installing. Send it before onboarding, not after. |
| Survey `onboarding_phone` | `request_phone`: phones only. |
| Survey `onboarding_app` | OS and browser, install guide + `add_to_home_screen`, `push_notification` (required), `request_cookie`. |
| Pause ~0.5 min | "Close the app; a test notification arrives in the next minute or two." |
| PushMessage | Test notification. |
| Wait, long (e.g. 10000 min), `body` → next unit | Continues when the participant opens the app (tapping the push opens it). Proves push works before the ESM starts. |
| Survey `schedule` etc. | Then the beep loop: |
| Wait until the next beep (`relative_to`), `body` → self-report survey (optional) | Opening the app between beeps starts an event-contingent report. |
| PushMessage beep | `time_to_live` ≈ the answer window, so a stale beep is dropped, not delivered late. |
| Wait answer window (e.g. 20 min), `body` → beep survey | Opening the app within the window goes straight to the survey. |
| Email reminder | Only reached when the window expired: the same prompt by email, for everyone. |
| Survey beep, SkipBackward to the loop start | |

Push is mandatory here and email is a reminder on every missed beep. That keeps one
path for everybody. If the study must admit people without push (desktop users, old
iPhones), make the push item optional and branch on the subscription instead:

```r
# SkipForward condition: no subscription → email-only beep loop
is.na(last(onboarding_app$push)) || !startsWith(last(onboarding_app$push), "{")
```

## Key JSON

```json
{"type": "PushMessage", "position": 40, "description": "beep",
 "topic": "New questions for you", "message": "Please answer a few short questions.",
 "priority": "high", "time_to_live": 1200, "badge_count": 1,
 "vibrate": true, "require_interaction": true, "renotify": true, "silent": false},
{"type": "Wait", "position": 50, "description": "answer window, open app → survey",
 "wait_minutes": 20, "body": 80},
{"type": "Email", "position": 60, "description": "reminder after a missed push",
 "subject": "Please answer a few questions", "body": "{{login_link}}"},
{"type": "Survey", "position": 80, "description": "beep survey"}
```

`topic` is the notification title, `message` its text; both take inline R.

## Gotchas

- **Write every flag.** On upload, `require_interaction` and `renotify` become **0 when
  left out**, although formr's own defaults are on.
- **PushMessage never waits.** It sends (or not) and moves on. The unit's result says
  what happened: `sent`, `no_subscription`, `error`, `message_parse_failed`,
  `title_parse_failed` (`test_session` history; admin → Logs → Push Messages). A
  participant without a subscription silently gets nothing, hence the email reminder.
- **No retries, and avoid `silent`.** iOS cancels a subscription after a few pushes it
  considers silent; a cancelled subscription is stored as `expired`.
- **Timing.** A push after a Pause/Wait goes out when the cron next processes the
  session, typically within a minute or two, not to the second.
- **iOS:** push only in the installed app (opened via its icon, not in Safari), iOS 16.4
  or later, installed from Safari (Share → Add to Home Screen; there is no install
  button). Ask for install before push; otherwise the push item stores
  `ios_install_required`.
- **Android:** Chrome can allow push in the browser without installing; still steer
  people to the installed app (browser data gets cleared, tabs get lost).
- **Embedded browsers** (links opened in mail apps, Instagram, …) cannot install. Tell
  participants to open their personal link (`.formr$login_link` in a label) in Safari
  or Chrome; the session continues there.
- **A required `request_cookie`** blocks people who accept only necessary cookies; say in
  the label why the cookies are needed.
- **showif across pages in the browser:** an item's showif that reacts to a click on the
  same page is evaluated client-side and sees only that page's items. Branching the
  install guide by OS: put the OS question on an earlier page or gate on the clicked
  item's own showif.

## Testing

Scenarios cannot receive pushes: with no subscription each PushMessage records
`no_subscription` and the session moves on, so routing (Waits, the email fallback, a
subscription branch) can be tested as usual. Delivery needs a real phone: generate the
manifest, open a `test_session` link on an iPhone and an Android phone, install, allow,
and wait for the test push. When a participant reports no notifications: opened via the
app icon? notifications allowed for the app in the phone settings? focus / do-not-disturb
off? If the reminder emails arrive, the run works and only push is missing.
