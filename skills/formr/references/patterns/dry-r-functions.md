# Shared R Functions in custom_r

*Problem.* The same R code (guards against `NULL` and `NA`, JSON parsing, phone number
formatting, scoring) is copied into many conditions and calculate items. A correction
then requires editing every copy, and the copies diverge over time.

*Application.* Runs in which two or more units share nontrivial R code, or in which
conditions repeatedly reimplement the same defensive checks.

## Structure

Named functions and global objects are defined once in the run's `custom_r` setting
(Settings > R Functions; the formr-mcp setting `custom_r`). formr inserts this code
before every R evaluation, so the functions can be called by name in showifs, values,
conditions, labels, Page and Email bodies, and External units.

## Mechanism

`custom_r` is the run-level counterpart of custom CSS and JavaScript. It is stored in the
structure file under `settings.custom_r` and can be updated with
`update_run_settings(custom_r = ...)`. One restriction applies: A function in `custom_r`
cannot access variables of the inline R code. It has access only to its arguments and to
global objects, so survey data must be passed explicitly (e.g.,
`is_done(VIBE_SQ1_ready$ended)`).

## Key R Code

**Definition in custom_r**

```r
# --- Settings > R Functions (custom_r); inserted before every R evaluation ---
# Functions receive data as arguments; they cannot access variables of inline R code.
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

**Calls elsewhere in the run**

```r
# --- anywhere in the run (condition, value, showif, body) ---
is_done(VIBE_SQ1_ready$ended)            # replaces the repeated NULL/NA guard
safe_parse_json(network_1, empty_edges)  # data and fallback passed as arguments
```

## Pitfalls

- Functions receive data as arguments; they cannot access variables of inline R code.
- `custom_r` is included in the structure file under `settings.custom_r`; it is updated
  with `update_run_settings`.
- Suitable candidates include multilevel `exists()`/`is.null()`/`length()`/`is.na()`
  guards, `safe_parse_json()`, `transform_phone_number()`, and scoring formulas.
