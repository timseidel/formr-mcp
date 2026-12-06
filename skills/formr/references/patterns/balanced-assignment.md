# Dynamic condition balancing (smaller cell wins)

**Problem:** Assign each new participant to whichever experimental group currently has fewer COMPLETED sessions.

**When to use:** Between-subjects designs wanting roughly equal, completion-weighted cells without a fixed randomization list.

## Structure

A `group_selector` Survey whose `calculate` (named e.g. `group`) does the assignment behind a loading screen, then your real questionnaire Survey that shows the group via `current(group_selector$group)` and records a completion flag the next person's balancing reads.

## How it works

The calculate fetches everyone's data, counts completed participants per cell, and returns the smaller one. Because the fetch is slow, wrap it in the loading-screen pattern.

## Key R

**calculate `group`**

```r
library(dplyr)
formr_api_authenticate()  # no args inside a run — formr injects a run-scoped token

# join = TRUE across multiple surveys renames columns to <item>_<survey>, hence
# group_group_selector / question_questionnaire below.
df <- formr_api_fetch_results(
  run_name   = .formr$run_name,
  surveys    = c("group_selector", "questionnaire"),
  item_names = c("group", "question"),
  join       = TRUE
)

# Count only participants who COMPLETED the questionnaire (question == 1), so drop-outs
# don't count against the cell they were assigned to.
completed <- !is.na(df$question_questionnaire) & df$question_questionnaire == 1
n_exp  <- sum(completed & df$group_group_selector == "experimental", na.rm = TRUE)
n_ctrl <- sum(completed & df$group_group_selector == "control",      na.rm = TRUE)

ifelse(n_exp <= n_ctrl, "experimental", "control")  # smaller cell wins; tie -> experimental
```

## Gotchas

- join=TRUE renames columns to <item>_<survey> — reference df$group_group_selector, not df$group. This trips up nearly everyone.
- Count only COMPLETED participants or drop-outs bias the cells.
- `current(survey$item)` reads from a DIFFERENT survey in the same run; a bare variable only works on the calculate's own page.
