# Adaptive Testing Loop With a Convergence Criterion

*Problem.* Items are administered repeatedly, an estimate is updated after each round,
and administration stops once the estimate has converged, as in adaptive testing based on
item response theory (IRT).

*Application.* Computerized adaptive testing, staircase procedures, and other
measurements that iterate until convergence.

## Structure

A Survey unit administers an item or block and updates the estimate (in a calculate item
or an External unit). Two control units follow: a SkipForward unit whose condition tests
for convergence and exits to the end, and a SkipBackward unit with the condition `TRUE`
that returns to the survey. The exit test must precede the loop.

## Mechanism

After each block, the SkipForward unit tests for convergence and jumps to the end if the
criterion is met; otherwise, the run proceeds to the SkipBackward unit, which repeats the
loop. The IRT computations (e.g., with catR or mirt) are performed in a calculate item or
External unit within the block and are suitable for a helper function in `custom_r` (see
the pattern `dry-r-functions`).

## Key R Code

**SkipForward convergence condition**

```r
# SkipForward condition: exit the loop once the estimate has converged.
# Replace adaptive_block / est_theta_se with the survey and its SE column.
se  <- as.numeric(adaptive_block$est_theta_se)
n   <- length(se)
last_se   <- if (n >= 1) se[n] else NA_real_
se_change <- if (n >= 2) abs(se[n] - se[n - 1]) else 1   # 1 = not converged in early rounds
isTRUE(last_se <= 0.5 || se_change <= 0.003)
```

## Pitfalls

- The order of units is essential: the exit test (SkipForward) must precede the loop
  (SkipBackward).
- The convergence computation must handle early rounds, in which too few estimates exist
  to compute a difference. The length checks above achieve this without `tryCatch()`.
