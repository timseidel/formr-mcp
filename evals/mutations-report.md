# Mutation eval: static checks

Corpus: 31 runs that work on the engine. R syntax check: on.

- **Detection** (static mutants): 405/406 (100%)
- **False alarms** (equivalent mutants with a new finding): 0/111
- **Gap mutants** (real bugs no static check should see) that something flagged anyway: 3/66

## Static mutants by operator

| Operator | Detected | Expected finding | Missed in |
|---|---|---|---|
| count_without_comparison | 9/9 | R-SKIP-5 | - |
| cron_off | 9/9 | R-QUEUE-1 | - |
| cron_only_email_after_survey | 3/3 | R-EMAIL-1 | - |
| dangling_if_true | 37/37 | dangling_target | - |
| dotted_item_name | 49/49 | item_name | - |
| drop_choices | 19/19 | missing_choices, undefined_choice_list | - |
| duplicate_item_name | 34/34 | item_name | - |
| eq_to_assign | 13/13 | assign_in_condition, r_syntax | - |
| item_typo | 46/46 | missing_item | - |
| loop_survey_no_expiry | 4/4 | R-SURVEY-3 | - |
| loop_target_off_by_one | 8/8 | R-EXEC-3 | - |
| minutes_and_time | 4/4 | R-PAUSE-1 | - |
| number_without_range | 12/12 | number_no_range | - |
| pause_to_wait | 5/5 | R-WAIT-1 | - |
| remove_final_page | 30/31 | R-MOVE-2, dangling_target | repair-diary-end/reference.json |
| reserved_item_name | 16/16 | item_name | - |
| survey_typo | 48/48 | missing_survey | - |
| swap_last_two | 18/18 | R-MOVE-2, unreachable | - |
| unbalanced_paren | 41/41 | r_syntax | - |

### Missed

- `remove_final_page` in repair-diary-end/reference.json: removed the final Endpage at 70

### Extra findings on detected mutants

Usually follow-on findings (a renamed item breaks the R that uses it).

- `dangling_if_true` also gave `unreachable` (14×)
- `dotted_item_name` also gave `missing_item` (29×)
- `duplicate_item_name` also gave `missing_item` (14×)
- `reserved_item_name` also gave `missing_item` (8×)

## False alarms on equivalent changes

None (111 equivalent mutants).

## Gap mutants

| Operator | Mutants | Flagged by something |
|---|---|---|
| bare_item_typo | 8 | 0 |
| comparison_off_by_one | 17 | 0 |
| drop_isTRUE | 7 | 0 |
| first_row_instead_of_last | 8 | 0 |
| loop_target_off_by_one | 12 | 3 |
| more_shuffle_groups | 1 | 0 |
| negated_comparison | 13 | 0 |

## Findings on the clean runs

These runs work on the engine: an error here is a false positive; check each warning.

- **diary-14-days/reference.json**
  - [warning] `R-SURVEY-3`: Survey 'evdiary' at position 40 is inside the timed loop 20-50 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. Fin
- **edit-diary/reference.json**
  - [warning] `R-SURVEY-3`: Survey 'ref_daily' at position 40 is inside the timed loop 30-50 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. F
- **esm-email-feedback/reference.json**
  - [warning] `R-SURVEY-3`: Survey 'esmdiary' at position 40 is inside the timed loop 20-50 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. Fi
- **points-diary/reference.json**
  - [warning] `R-SURVEY-3`: Survey 'rpts_diary' at position 30 is inside the timed loop 20-40 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. 
- **repair-coping-tips/reference.json**
  - [warning] `R-SURVEY-3`: Survey 'ref_diary' at position 30 is inside the timed loop 20-60 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. F
  - [warning] `R-SURVEY-3`: Survey 'ref_tips' at position 50 is inside the timed loop 20-60 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. Fi
- **repair-diary-end/reference.json**
  - [warning] `unreachable`: Position 70 'dropped out' appears unreachable — no path from the first unit reaches it (Page/Endpage units end the session; only a branch can jump past them). Fine if participants are moved there by hand
  - [warning] `R-SURVEY-3`: Survey 'ref_diary' at position 20 is inside the timed loop 20-50 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. F
- **live-aggregate-feedback/run.json**
  - [warning] `unreachable`: Position 30 'Reached only by an administrator's move' appears unreachable — no path from the first unit reaches it (Page/Endpage units end the session; only a branch can jump past them). Fine if participants are moved th
- **loop-state-snapshot/run.json**
  - [warning] `R-SURVEY-3`: Survey 'diary' at position 40 is inside the timed loop 10-50 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. Fine 
- **waiting-room/run.json**
  - [warning] `unreachable`: Position 60 'Placeholder for the group task' appears unreachable — no path from the first unit reaches it (Page/Endpage units end the session; only a branch can jump past them). Fine if participants are moved there by ha
