# Share repeating R via custom_r (keep runs DRY)

**Problem:** The same R (null/NA guards, JSON parsing, phone formatting, scoring) is copy-pasted into many conditions/calculates, so a fix means editing N places and each copy drifts.

**When to use:** Any run where ≥2 units share non-trivial R, or where a condition keeps re-deriving the same defensive scaffolding.

## Structure

Define named functions and globals once in the run's custom_r store (Settings -> R Functions; the MCP setting `custom_r`). formr injects them before EVERY R evaluation, so they're callable by name in showif, value, condition, label, Page/Email body, and External code.

## How it works

custom_r is the run-level analogue of custom CSS/JS. Read it from settings.custom_r in the structure file, write it with update_run_settings(custom_r=...). The single hard rule: a custom_r function CANNOT see variables from inline R code — it only sees its own arguments and globals, so pass survey data in explicitly (e.g. is_done(VIBE_SQ1_ready$ended)).

## Key R

**define once in custom_r**

```r
# --- Settings -> R Functions (custom_r) — injected before EVERY R evaluation ---
# Functions take data as arguments; they cannot see variables from inline R code.
is_done <- function(ended_col) {
  !is.null(ended_col) && length(ended_col) > 0 && !all(is.na(ended_col))
}
safe_parse_json <- function(json_str, fallback) {
  tryCatch({
    p <- jsonlite::fromJSON(json_str)
    if (!is.data.frame(p)) p <- as.data.frame(p, stringsAsFactors = FALSE)
    if (!all(c("from", "to") %in% names(p))) fallback else p
  }, error = function(e) fallback)
}
```

**call from anywhere in the run**

```r
# --- then anywhere in the run (condition / value / showif / body) ---
is_done(VIBE_SQ1_ready$ended)            # instead of re-writing the 6-line null/NA guard each time
safe_parse_json(network_1, empty_edges)  # pass the data + fallback in as arguments
```

## Gotchas

- Functions take data as ARGUMENTS — they can't see inline-R variables.
- custom_r round-trips in the structure file under settings.custom_r; update it with update_run_settings.
- Good candidates: the 6-level exists/is.null/length/is.na guards, safe_parse_json, transform_phone_number, scoring formulas.
