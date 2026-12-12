# Mutation eval: static checks

Corpus: 26 runs that work on the engine. R syntax check: on.

- **Detection** (static mutants): 340/340 (100%)
- **False alarms** (equivalent mutants with a new finding): 0/90
- **Gap mutants** (real bugs no static check should see) that something flagged anyway: 2/52

## Static mutants by operator

| Operator | Detected | Expected finding | Missed in |
|---|---|---|---|
| count_without_comparison | 6/6 | R-SKIP-5 | - |
| cron_off | 6/6 | R-QUEUE-1 | - |
| cron_only_email_after_survey | 3/3 | R-EMAIL-1 | - |
| dangling_if_true | 29/29 | dangling_target | - |
| dotted_item_name | 40/40 | item_name | - |
| drop_choices | 17/17 | missing_choices, undefined_choice_list | - |
| duplicate_item_name | 28/28 | item_name | - |
| eq_to_assign | 12/12 | assign_in_condition, r_syntax | - |
| item_typo | 39/39 | missing_item | - |
| loop_survey_no_expiry | 2/2 | R-SURVEY-3 | - |
| loop_target_off_by_one | 8/8 | R-EXEC-3 | - |
| minutes_and_time | 2/2 | R-PAUSE-1 | - |
| number_without_range | 10/10 | number_no_range | - |
| pause_to_wait | 4/4 | R-WAIT-1 | - |
| remove_final_page | 26/26 | R-MOVE-2, dangling_target | - |
| reserved_item_name | 16/16 | item_name | - |
| survey_typo | 40/40 | missing_survey | - |
| swap_last_two | 17/17 | R-MOVE-2, unreachable | - |
| unbalanced_paren | 35/35 | r_syntax | - |

### Extra findings on detected mutants

Usually follow-on findings (a renamed item breaks the R that uses it).

- `dangling_if_true` also gave `unreachable` (6×)
- `dotted_item_name` also gave `missing_item` (25×)
- `duplicate_item_name` also gave `missing_item` (12×)
- `reserved_item_name` also gave `missing_item` (8×)

## False alarms on equivalent changes

None (90 equivalent mutants).

## Gap mutants

| Operator | Mutants | Flagged by something |
|---|---|---|
| bare_item_typo | 8 | 0 |
| comparison_off_by_one | 11 | 0 |
| drop_isTRUE | 5 | 0 |
| first_row_instead_of_last | 7 | 0 |
| loop_target_off_by_one | 8 | 2 |
| more_shuffle_groups | 1 | 0 |
| negated_comparison | 12 | 0 |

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
- **loop-state-snapshot/run.json**
  - [warning] `R-SURVEY-3`: Survey 'diary' at position 40 is inside the timed loop 10-50 but has no start window (expire_invitation_after = 0): a participant who ignores one invitation stays at this survey and receives no further invitations. Fine 
