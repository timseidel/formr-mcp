# Adaptive loop with a convergence stopping rule

**Problem:** Administer items repeatedly, updating an estimate each round, and stop once it converges (adaptive/IRT testing).

**When to use:** Computerized adaptive testing, staircase procedures, any iterate-until-converged measurement.

## Structure

A Survey that administers an item/block and updates the estimate (in a calculate or External). Then TWO control units: a SkipForward whose condition is the convergence check (exit to the end), followed by SkipBackward(TRUE) that loops back to the survey. The exit check must come FIRST.

## How it works

After the block, the SkipForward tests convergence and jumps to the end if met; otherwise control falls through to the SkipBackward, which loops. The heavy IRT math (catR/mirt) lives in a calculate or External inside the block — strong candidate for a custom_r helper (see dry-r-functions).

## Key R

**SkipForward convergence condition**

```r
# SkipForward condition: exit the loop once the estimate has converged.
# Replace adaptive_block / est_theta_se with your survey + SE column.
se  <- as.numeric(adaptive_block$est_theta_se)
n   <- length(se)
last_se   <- if (n >= 1) se[n] else NA_real_
se_change <- if (n >= 2) abs(se[n] - se[n - 1]) else 1   # 1 = "not converged" for early rounds
isTRUE(last_se <= 0.5 || se_change <= 0.003)
```

## Gotchas

- Order matters: exit-check (SkipForward) before the loop (SkipBackward).
- Guard the convergence math for early rounds (too few estimates to diff) — the length checks above do this without tryCatch.
