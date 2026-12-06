# JSON State Store for Shared State

*Problem.* Structured state must accumulate across participants (e.g., a social
network, a booking grid, a running inventory), but formr provides no mutable run-level
storage.

*Application.* Growing, structured state shared across participants, such as network
edges, reserved time slots, or multifield records that persist beyond a single survey.

## Structure

Each session stores its records as a JSON string in a calculate item (one item, or
several such as `edge_1`, `edge_2`, `edge_3`). Because formr appends a new database row at
each evaluation, these items accumulate a history automatically. To use the state, a
calculate item reconstructs the overall state: It retrieves the values of all sessions
with `join = TRUE`, parses each value with error handling, combines the rows, and retains
the most recent record per key, excluding deletion markers.

## Mechanism

formr's storage is append-only: Each evaluation of a calculate item, including each
iteration of a SkipBackward loop, writes a new row identified by session, iteration, and
timestamp. Values cannot be modified in place, and no session can overwrite the data of
another session, so writes are never lost. The design must instead address two aspects
of reading:

1. A session or item can have many rows, so the state must be reduced to the most recent
   record per key (e.g., with `group_by()` and `filter(timestamp == max(timestamp))`, or
   with `last()`).
2. Reads are not synchronized. Two participants who act simultaneously each compute a
   snapshot that lacks the other's newly written row. The risk is therefore duplicate
   decisions (e.g., both reserve the last slot or both are assigned to the smaller
   condition), not data loss. The design must tolerate such cases, for example, by
   overallocating and reconciling later or by making decisions idempotent. formr offers
   no atomic reservation.

The pattern `covariate-balancing` is a special case with one record per session that is
reconstructed by balancr.

## Key R Code

**safe_parse_json (tolerant parser with a schema-matched fallback)**

```r
# Preferably defined in custom_r, so that all units share one tested parser
# (see the pattern dry-r-functions).
safe_parse_json <- function(json_str) {
  fallback <- data.frame(
    timestamp = NA_character_, session = NA_character_,
    from = NA_character_, to = NA_character_, remove = NA_character_,
    stringsAsFactors = FALSE)                 # columns must match the columns read back
  tryCatch({
    parsed <- jsonlite::fromJSON(json_str)
    if (!is.data.frame(parsed)) parsed <- as.data.frame(parsed, stringsAsFactors = FALSE)
    if (!all(c("from", "to") %in% names(parsed))) fallback else parsed
  }, error = function(e) fallback)            # an empty or malformed cell must not fail
}
```

**Writing: appending the session's record**

```r
# Value of a calculate item (e.g., edge_1). Reevaluations add history rather than
# overwriting it.
formr_api_authenticate()
record <- list(
  timestamp = format(Sys.time(), "%Y-%m-%d %H:%M:%OS6"),   # ordering key for reconstruction
  session   = survey_run_sessions$session,
  from      = survey_run_sessions$session,
  to        = current(connect$target),
  remove    = "FALSE")                                       # "TRUE" marks a deletion
jsonlite::toJSON(record, auto_unbox = TRUE)                  # stored as a new row
```

**Reading: reconstructing the overall state**

```r
formr_api_authenticate()
raw <- formr_api_fetch_results(.formr$run_name,
         item_names = c("edge_1", "edge_2", "edge_3"), join = TRUE)  # all sessions, all rows

state <- raw |>
  tidyr::pivot_longer(tidyselect::starts_with("edge"),
                      values_to = "payload", values_drop_na = TRUE) |>
  dplyr::mutate(
    payload = stringr::str_trim(payload),
    payload = dplyr::if_else(stringr::str_starts(payload, stringr::fixed("[")),
                             payload, paste0("[", payload, "]")),     # wrap a single object
    parsed  = purrr::map(payload, safe_parse_json)) |>
  tidyr::unnest(parsed) |>
  dplyr::filter(!is.na(from), !is.na(to)) |>
  dplyr::group_by(from, to) |>
  dplyr::filter(timestamp == max(timestamp), remove != "TRUE") |>     # most recent; no deletions
  dplyr::slice(1) |> dplyr::ungroup()
```

## Pitfalls

- formr never overwrites values. Each evaluation of a calculate item, and each loop
  iteration, appends a row identified by session, iteration, and timestamp. Append-only
  storage is the data model rather than a feature to implement; lost writes do not occur.
- The actual risk is concurrency: Without locking, simultaneous participants act on
  snapshots that lack each other's pending rows (e.g., double reservations or assignment
  of both to the smaller condition). Outcomes must be tolerable or idempotent, because
  formr provides no atomic reservation.
- Reading must resolve the history: A session or item can return several rows (one per
  iteration), which are reduced to the most recent record per key with `group_by()` and
  `filter(timestamp == max(...))`, or with `last()` or `tail()`.
- Rows cannot be deleted. Deletions are recorded as markers (`remove = "TRUE"`) and are
  excluded during reconstruction.
- The fallback schema of `safe_parse_json()` must include every column that is read back,
  including `session` with `join = TRUE`; otherwise, `unnest()` or `bind_rows()` fails on
  a single malformed cell.
- `jsonlite::fromJSON()` returns a list rather than a data frame for a single object. It
  must be converted with `as.data.frame()`, or the object must be wrapped in an array
  before parsing.
- The state grows with every iteration and participant. Records should be kept compact,
  because the storage column (MEDIUMTEXT) is finite.
- `safe_parse_json()` and the reconstruction should be defined in `custom_r`, so that all
  units share one tested implementation (see the pattern `dry-r-functions`).
