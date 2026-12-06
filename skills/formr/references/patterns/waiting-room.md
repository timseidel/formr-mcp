# Waiting room — synchronize participants

**Problem:** Hold participants at a position until an admin (or a paired participant) releases a batch — e.g. dyadic/group studies, matchmaking.

**When to use:** Real-time coordination: park sessions at one position, then move them together with formr_api_session_action().

## Structure

A menu Survey (mc_button: wait / advance) + a SkipForward routing 'advance' to an admin panel. A waiting Survey whose hidden submit has type_options "2000" (auto-refresh every 2 s), followed by SkipBackward(TRUE) back to itself — the polling loop. An admin Survey whose calculate calls formr_api_session_action(move_to_position) on everyone parked in the waiting room.

## How it works

The 2 s auto-submit + SkipBackward(TRUE) refresh the waiting page on a timer. Moving a session to another position from the admin panel breaks it out of the loop. Hide the progress bar with custom CSS (`.progress { visibility: hidden !important; }`) so it doesn't look stuck.

## Key R

**admin advance calculate**

```r
library(dplyr)
formr_api_authenticate()

waiting_users <- formr_api_sessions(.formr$run_name) |>   # all sessions + positions
  filter(position == 20) |> pull(session)                 # everyone parked in the waiting room

if (length(waiting_users) > 0) {
  formr_api_session_action(.formr$run_name, action = "move_to_position",
                           position = 10, session_codes = waiting_users)  # release the batch
}
TRUE
```

## Gotchas

- type_options is a string: '2000' (poll every 2 s), 'auto' (submit on choice).
- The releasing admin uses formr_api_session_action(action='move_to_position'); participants can't release themselves.
