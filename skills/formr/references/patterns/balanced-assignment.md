# Dynamic Condition Balancing

_Example run: `balanced-assignment.run.json` (next to this file). Copy it to `formr/<run>/run.json` as a starting point; set `name` to the run's name._

*Problem.* Each new participant is assigned to the experimental condition that currently
has fewer completed sessions.

*Application.* Between-subjects designs that require approximately equal cell sizes,
weighted by completion, without a fixed randomization list.

## Structure

A `group_selector` survey contains a calculate item (e.g., `group`) that performs the
assignment behind a loading screen. The main questionnaire follows; it displays the
group via `current(group_selector$group)` and records a completion indicator that the
assignment of subsequent participants reads.

## Mechanism

The calculate item retrieves the data of all participants, counts completed
participants per condition, and returns the condition with fewer completions. Because
the retrieval takes time, it should be combined with the pattern `loading-screen`.

## Key R Code

**calculate `group`**

```r
library(dplyr)
formr_api_authenticate()  # no arguments inside a run; formr provides a run-scoped token

# join = TRUE across several surveys renames columns to <item>_<survey>, hence
# group_group_selector and question_questionnaire below.
df <- formr_api_fetch_results(
  run_name   = .formr$run_name,
  surveys    = c("group_selector", "questionnaire"),
  item_names = c("group", "question"),
  join       = TRUE
)

# Count only participants who completed the questionnaire (question == 1), so that
# dropouts are not counted toward the condition to which they were assigned.
completed <- !is.na(df$question_questionnaire) & df$question_questionnaire == 1
n_exp  <- sum(completed & df$group_group_selector == "experimental", na.rm = TRUE)
n_ctrl <- sum(completed & df$group_group_selector == "control",      na.rm = TRUE)

ifelse(n_exp <= n_ctrl, "experimental", "control")  # smaller cell; ties -> experimental
```

## Pitfalls

- `join = TRUE` renames columns to `<item>_<survey>`. The column is therefore
  `df$group_group_selector`, not `df$group`. This is the most frequent error with this
  pattern.
- Only completed participants should be counted; otherwise, dropouts bias the cell
  sizes.
- `current(survey$item)` reads from another survey in the same run; a bare item name
  works only on the calculate item's own page.
