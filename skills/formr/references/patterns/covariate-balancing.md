# Confounder balancing on continuous covariates

**Problem:** Balance conditions across continuous confounders (age, weight, ...), not just equal cell counts.

**When to use:** Designs where pre-treatment covariates must be balanced between conditions (online covariate balancing / minimization).

## Structure

A Survey collecting the covariate items, a submit (execution boundary), then a `calculate` (`bwd_result`) calling balancr::bwd_assign_next(). The assignment is shown by parsing the returned JSON inline: `` `r jsonlite::fromJSON(bwd_result)$assignment` ``.

## How it works

State is stored as a JSON string inside the calculate item itself — each participant deserializes the prior state, adds their data, and re-serializes (stateless, DB-backed). The submit before the calculate is an execution boundary: covariates aren't available until it's posted.

## Key R

**calculate `bwd_result`**

```r
library(balancr)
formr_api_authenticate()

# Fixed population estimates (Mean, SD) — must stay constant across ALL participants.
est_age_mean <- 40; est_age_sd <- 15
est_weight_mean <- 75; est_weight_sd <- 20

# age / weight are items in THIS survey, so formr exposes them as bare variables.
scaled_age    <- (age - est_age_mean) / est_age_sd
scaled_weight <- (weight - est_weight_mean) / est_weight_sd

# Fetch all prior participants' covariates + the JSON state stored in bwd_result.
past_data <- suppressMessages(formr_api_fetch_results(
  run_name = .formr$run_name, item_names = c("bwd_result", "age", "weight"), join = TRUE))
past_data$age    <- (past_data$age    - est_age_mean)    / est_age_sd     # SAME estimates!
past_data$weight <- (past_data$weight - est_weight_mean) / est_weight_sd

result <- balancr::bwd_assign_next(
  current_covariates     = c(scaled_weight, scaled_age),
  history                = past_data,
  history_covariate_cols = c("age", "weight"),
  bwd_settings           = list(N = 300, D = 2))

result$json_result  # return the JSON state; formr stores it back into this calculate item
```

## Gotchas

- Scale history with the EXACT SAME fixed estimates you scale the current participant with.
- Requires the `balancr` R package.
- The JSON state in bwd_result is a special case of json-state-store (one row per session) — see that pattern for the concurrency caveats.
- For a demo that lets people re-enter, add SkipBackward(TRUE, if_true=first position); omit it in a real study so participants aren't trapped in a loop.
