# Covariate Balancing on Continuous Variables

*Problem.* Conditions are balanced on continuous confounding variables (e.g., age,
weight) rather than on cell sizes alone.

*Application.* Designs in which pretreatment covariates must be balanced across
conditions (online covariate balancing or minimization).

## Structure

A Survey unit (here named `covariates`) collects the covariates, followed by a submit item (an execution boundary)
and a calculate item (`bwd_result`) that calls `balancr::bwd_assign_next()`. The
assignment is displayed by parsing the returned JSON inline:
`` `r jsonlite::fromJSON(bwd_result)$assignment` ``.

## Mechanism

The state is stored as a JSON string in the calculate item itself. Each participant's
evaluation deserializes the previous state, adds the participant's data, and serializes
the result again; the state is thus stored in the database rather than in the run. The
submit item before the calculate item constitutes an execution boundary: The covariates
are available only after they have been submitted.

## Key R Code

**calculate `bwd_result`**

```r
library(balancr)
formr_api_authenticate()

# Fixed population estimates (mean, SD); must remain identical for all participants.
est_age_mean <- 40; est_age_sd <- 15
est_weight_mean <- 75; est_weight_sd <- 20

# age and weight are items of this survey and are therefore available as bare names.
scaled_age    <- (age - est_age_mean) / est_age_sd
scaled_weight <- (weight - est_weight_mean) / est_weight_sd

# Retrieve the covariates of all participants and the JSON state in bwd_result.
# surveys = "covariates" keeps the item names unchanged (see pitfalls).
past_data <- suppressMessages(formr_api_fetch_results(
  run_name = .formr$run_name, surveys = "covariates",
  item_names = c("bwd_result", "age", "weight")))
# The current participant's covariates were saved on the previous page and are therefore
# included; they enter only as current_covariates.
past_data <- past_data[past_data$session != .formr$login_code, ]
past_data$age    <- (past_data$age    - est_age_mean)    / est_age_sd     # same estimates
past_data$weight <- (past_data$weight - est_weight_mean) / est_weight_sd

result <- balancr::bwd_assign_next(
  current_covariates     = c(scaled_weight, scaled_age),
  history                = past_data,
  history_covariate_cols = c("age", "weight"),
  bwd_settings           = list(N = 300, D = 2))

result$json_result  # return the JSON state; formr stores it in this calculate item
```

## Pitfalls

- Previous participants' covariates must be scaled with exactly the same fixed estimates
  as the current participant's covariates.
- `surveys` must name this survey. Without it, the result contains every survey of the
  run, and as soon as the run has a second survey (e.g., a consent survey), all columns
  are renamed to `<item>_<survey>`: `past_data$age` is then `NULL`.
- The API returns saved answers of participants who have not finished, including the
  current participant. Without the exclusion by `.formr$login_code`, the current
  participant would also appear among the previous participants.
- The pattern requires the R package `balancr`.
- The JSON state in `bwd_result` is a special case of the pattern `json-state-store`
  (one record per session); the concurrency considerations described there apply.
- For a demonstration that participants may repeat, a SkipBackward unit with the
  condition `TRUE` can return to the first position. In an actual study, this unit must
  be omitted so that participants do not remain in a loop.
