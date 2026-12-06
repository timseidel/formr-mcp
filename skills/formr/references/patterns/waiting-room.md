# Waiting Room for Synchronizing Participants

*Problem.* Participants are held at one position until an administrator (or a paired
participant) releases a group, as in dyadic or group studies and matching procedures.

*Application.* Real-time coordination in which sessions are held at one position and
then moved together with `formr_api_session_action()`.

## Structure

A menu survey (an `mc_button` item with the options *wait* and *advance*) is followed by
a SkipForward unit that routes *advance* to an administrator panel. A waiting survey
contains a hidden submit item with `type_options` `"2000"` (automatic refresh every 2 s)
and is followed by a SkipBackward unit with the condition `TRUE` that returns to it,
which forms the polling loop. An administrator survey contains a calculate item that
calls `formr_api_session_action(move_to_position)` for all sessions in the waiting room.

## Mechanism

The automatic submit every 2 s and the SkipBackward unit refresh the waiting page at a
fixed interval. Moving a session to another position from the administrator panel ends
the loop for that session. The progress bar should be hidden with custom CSS
(`.progress { visibility: hidden !important; }`) so that the page does not appear to
have stalled.

## Key R Code

**calculate item for releasing participants (administrator)**

```r
library(dplyr)
formr_api_authenticate()

waiting_users <- formr_api_sessions(.formr$run_name) |>   # all sessions and positions
  filter(position == 20) |> pull(session)                 # sessions in the waiting room

if (length(waiting_users) > 0) {
  formr_api_session_action(.formr$run_name, action = "move_to_position",
                           position = 10, session_codes = waiting_users)  # release the group
}
TRUE
```

## Pitfalls

- `type_options` is a string: `'2000'` (polling every 2 s) or `'auto'` (submission upon
  selection).
- Participants are released by the administrator through
  `formr_api_session_action(action = 'move_to_position')`; participants cannot release
  themselves.
