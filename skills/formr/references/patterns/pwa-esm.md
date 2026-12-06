# Experience Sampling as a Progressive Web App

_Last verified on the formr engine: 2026-12-06, formr 3a7e07c (2026-12-06)._

*Problem.* Participants are prompted several times a day on their phone, as with
dedicated experience sampling method (ESM) apps, without an app distributed through an
app store.

*Application.* ESM, diary, and event-contingent designs in which prompts should reach
the phone directly. This is the default approach for ESM studies in formr; prompts by
email only are the fallback, and SMS (pattern `external-api-dispatch`) is the exception.

## Components Provided by formr

Every formr run can be installed on the phone's home screen as a progressive web app
(PWA). The installed app receives push notifications in the same way as a native app.
The components are as follows:

| Component | Function |
|-------|--------------|
| `request_phone` item | Detects whether the device is a phone or a computer; on a computer, it displays a QR code for continuing on the phone. Stores `is_phone`, `is_desktop`, `qr_scanned`, or `not_checked`. |
| `add_to_home_screen` item | Installation button or instructions. Stores, for example, `added`, `already_added`, `not_added`, or `declined`. Requires `choices` (the button label). |
| `push_notification` item | Requests permission for notifications. Stores the *subscription JSON* or the reason for its absence: `not_requested`, `permission_denied`, `ios_install_required`, `not_supported`, `invalid_config`, `expired`, and others. Requires `choices`. If the item is required, only a subscription allows the participant to proceed. |
| `request_cookie` item | Consent to functional cookies, which keep the session in the installed app. |
| `PushMessage` unit | Sends a notification to the participant's most recent subscription. Tapping the notification opens the run with the participant's session code. |

## Required Manual Step: Generating the Manifest

This step cannot be performed through the API. Before any test on a phone, the
researcher opens the run in the formr administration interface, navigates to the
PWA/manifest section of the run settings, and selects *Generate manifest* (uploading app
icons there also generates it). This creates the run's push keys. Without them, the push
item stores `invalid_config`, and every PushMessage ends with `error` "VAPID keys not
found for run." The manifest also defines the app's name and icon; a pilot run with a
separate name is installed as a separate app.

## Structure

A production study uses the following sequence:

| Unit | Purpose |
|------|---------|
| Survey: consent, followed by an Email with `{{login_link}}` | The personal link allows participants to return if the browser tab is lost while switching browsers or installing the app. It is sent before onboarding, not afterward. |
| Survey `onboarding_phone` | `request_phone`: phones only. |
| Survey `onboarding_app` | Operating system and browser, installation instructions with `add_to_home_screen`, `push_notification` (required), and `request_cookie`. |
| Pause, approximately 0.5 min | Instruction to close the app; a test notification arrives within 1–2 min. |
| PushMessage | Test notification. |
| Wait, long (e.g., 10,000 min), `body` refers to the next unit | Proceeds when the participant opens the app (tapping the notification opens it), which confirms that push notifications work before the ESM phase begins. |
| Survey `schedule` and related units | The prompt loop follows: |
| Pause, approximately 1 min | Start of the loop. Hands the session to cron, so that the following Wait holds (see *Waits reached by the participant*). |
| Wait until the next prompt (`relative_to`), `body` refers to a self-initiated report survey (optional) | Opening the app between prompts starts an event-contingent report. |
| PushMessage prompt | `time_to_live` approximately equal to the response window, so that an outdated prompt is discarded rather than delivered late. |
| Wait for the response window (e.g., 20 min), `body` refers to the prompt survey | Opening the app within the window leads directly to the survey. |
| Email reminder | Reached only after the window has elapsed: the same prompt by email, for all participants. |
| Prompt survey, SkipBackward to the Pause at the start of the loop | The self-initiated report survey is followed by the same SkipBackward. |

In this design, push notifications are mandatory, and every missed prompt is followed by
an email reminder, which keeps a single path for all participants. If participants
without push notifications must be admitted (e.g., desktop users or older iPhones), the
push item is made optional, and the run branches on the subscription:

```r
# SkipForward condition: no subscription -> prompt loop by email only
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

`topic` is the notification title and `message` its text; both support inline R.

## Pitfalls

- *Explicit flags.* On upload, `require_interaction` and `renotify` are set to 0 when
  omitted, although formr's own defaults are enabled. Every flag should therefore be
  specified.
- *No waiting.* A PushMessage unit sends the notification, if possible, and proceeds. Its
  result records the outcome: `sent`, `no_subscription`, `error`,
  `message_parse_failed`, or `title_parse_failed` (`test_session` history;
  administration interface > Logs > Push Messages). A participant without a subscription
  receives nothing, which is why the email reminder is needed.
- *No retries, and no silent notifications.* iOS cancels a subscription after several
  notifications that it classifies as silent; a canceled subscription is stored as
  `expired`.
- *Timing.* A notification after a Pause or Wait unit is sent when cron next processes
  the session, typically within 1–2 min rather than at the exact second.
- *Waits reached by the participant.* A Wait holds only when cron reaches it. When the
  participant's own request reaches it before it elapses, for example the request that
  submits a survey and then passes a SkipBackward to the Wait, formr jumps to the Wait's
  `body` at once. Without the Pause at the start of the loop, every submitted prompt or
  report would therefore open the self-initiated report survey again, and the next prompt
  would never be reached. The SkipBackward units must jump to the Pause, not to the Wait.
  `analyze_run` in formr-mcp warns about a Wait that a survey reaches in this way.
- *iOS.* Push notifications work only in the installed app (opened from its icon, not in
  Safari), from iOS 16.4 onward, and after installation from Safari (Share > Add to Home
  Screen; no installation button exists). Installation must therefore be requested
  before push permission; otherwise, the push item stores `ios_install_required`.
- *Android.* Chrome can grant push permission in the browser without installation.
  Participants should nevertheless be directed to the installed app, because browser
  data may be cleared and tabs may be lost.
- *Embedded browsers.* Browsers embedded in other apps (e.g., links opened in email apps
  or Instagram) cannot install the app. Participants should be instructed to open their
  personal link (`.formr$login_link` in a label) in Safari or Chrome, where the session
  continues.
- *Required cookie consent.* A required `request_cookie` item excludes participants who
  accept only necessary cookies; the label should explain why the cookies are needed.
- *Client-side showifs.* A showif that responds to a selection on the same page is
  evaluated in the browser and has access only to the items on that page. To branch the
  installation instructions by operating system, the operating system question should
  be placed on an earlier page, or the showif should refer to the selected item itself.

## Testing

Scenario tests cannot receive push notifications. Without a subscription, each
PushMessage records `no_subscription`, and the session proceeds, so routing (Wait units,
the email fallback, and a subscription branch) can be tested as usual. The scenario steps
`advance` and `skip_wait` end a Wait as if its time had elapsed and continue at the next
position; the jump to `body` is reached with `visit` while the Wait holds. Delivery requires
real devices: After the manifest has been generated, a `test_session` link is opened on
an iPhone and on an Android phone, the app is installed, notifications are allowed, and
the test notification is awaited. When a participant reports missing notifications, the
following should be checked: whether the app was opened from its icon, whether
notifications are allowed for the app in the phone settings, and whether focus or
do-not-disturb modes are disabled. If reminder emails arrive, the run is working, and
only push delivery is affected.
