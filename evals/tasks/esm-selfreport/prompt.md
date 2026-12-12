Set up a small experience sampling study in formr, run name `eval-esm`. Participants
start with an intake survey that asks for a nickname (`nickname`, text). Then they get
three prompts, one every two hours (counted from the intake). Each prompt is a short
survey asking for their current mood (`mood`, 1–5, required).

After submitting any survey, participants land on a page that says "Next prompt soon".
Between prompts they can also report an event whenever they want: from one minute after
their last submission on, opening their study link again starts a short self-report
survey (`event`, text: what happened). After a
self-report they are back on the "Next prompt soon" page, and the prompts keep their
schedule. When a prompt is due, opening the link shows the prompt. We remind participants
ourselves, so the run doesn't need to send emails or notifications.

After the third prompt they see a page saying "Thank you, NICKNAME" (with their
nickname). Build it on my formr server and test it.
