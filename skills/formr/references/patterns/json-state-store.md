# Stateless JSON state store (handle concurrency carefully)

**Problem:** You need to accumulate structured shared state across participants (a social network, a booking grid, a running tally of objects) but formr has no mutable run-level store.

**When to use:** Any growing, structured, cross-participant state: edges in a network, claimed slots, multi-field records that outlive a single survey.

## Structure

Each session stores its record(s) as a JSON string in a calculate item (one, or a few like edge_1/edge_2/edge_3). Because formr appends a new DB row on every evaluation, these accumulate a history automatically. To use the state, a `calculate` rebuilds the global picture: fetch every session's values with `join = TRUE`, parse each safely, row-bind, and resolve to the latest per key (dropping tombstones).

## How it works

formr storage is append-only by construction: every time a session evaluates a calculate item — including each pass through a SkipBackward loop — formr writes a NEW results row, keyed by session, iteration and timestamp. You cannot mutate a value in place or overwrite another session's data, so there are no lost writes. The care goes into READ and into races, not writes: (1) a session/item can have many rows, so resolve to the latest per key (group_by + filter timestamp == max, or last()); (2) reads are eventually consistent with no locking, so two participants acting at once each compute a snapshot that misses the other's just-written row — the hazard is duplicate DECISIONS (both claim the last slot, both get sent to the smaller cell), not lost data. Design so that's tolerable: over-allocate and reconcile, or make the decision idempotent; formr offers no atomic claim. covariate-balancing is a special case (one record per session, reconstructed by balancr).

## Key R

**safe_parse_json (tolerant, schema-matched fallback)**

```r
# Best kept in custom_r so every unit shares one tested parser (see dry-r-functions).
safe_parse_json <- function(json_str) {
  fallback <- data.frame(
    timestamp = NA_character_, session = NA_character_,
    from = NA_character_, to = NA_character_, remove = NA_character_,
    stringsAsFactors = FALSE)                 # columns must match what you read back
  tryCatch({
    parsed <- jsonlite::fromJSON(json_str)
    if (!is.data.frame(parsed)) parsed <- as.data.frame(parsed, stringsAsFactors = FALSE)
    if (!all(c("from", "to") %in% names(parsed))) fallback else parsed
  }, error = function(e) fallback)            # empty/garbled cell must not crash everyone
}
```

**write — append this session's record**

```r
# value of a calculate item (e.g. edge_1). Re-evaluations add history; they don't overwrite.
formr_api_authenticate()
record <- list(
  timestamp = format(Sys.time(), "%Y-%m-%d %H:%M:%OS6"),   # ordering key: reconstruction keeps latest
  session   = survey_run_sessions$session,
  from      = survey_run_sessions$session,
  to        = current(connect$target),
  remove    = "FALSE")                                       # "TRUE" = tombstone (a deletion)
jsonlite::toJSON(record, auto_unbox = TRUE)                  # formr stores this string as a new row
```

**read — reconstruct global state**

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
                             payload, paste0("[", payload, "]")),     # wrap a lone object as an array
    parsed  = purrr::map(payload, safe_parse_json)) |>
  tidyr::unnest(parsed) |>
  dplyr::filter(!is.na(from), !is.na(to)) |>
  dplyr::group_by(from, to) |>
  dplyr::filter(timestamp == max(timestamp), remove != "TRUE") |>     # latest wins; drop tombstoned
  dplyr::slice(1) |> dplyr::ungroup()
```

## Gotchas

- formr never overwrites: each calculate evaluation (and each loop iteration) appends a new row keyed by session + iteration + timestamp. Append-only is the data model, not something you implement — there are no lost writes to guard against.
- The real hazard is races, not lost data: with no locking, concurrent participants act on snapshots that miss each other's pending rows (double-booking, both-to-smaller-cell). Make the outcome tolerable/idempotent — there is no atomic claim.
- READ resolves history: a session/item can return several rows (one per iteration); collapse to the latest per key with group_by + filter(timestamp == max(...)) or last()/tail().
- Deletions: you can't remove a row, so append a tombstone (remove = "TRUE") and drop it during reconstruction.
- safe_parse_json's fallback schema must list EVERY column you read back — including `session` under join=TRUE — or unnest/bind_rows fails on a single bad cell.
- jsonlite::fromJSON returns a list (not a data.frame) for a single object — coerce with as.data.frame; wrap a lone object as an array before parsing.
- State grows unbounded across iterations/participants; keep payloads compact (result_log is MEDIUMTEXT but finite).
- Factor safe_parse_json + the reconstruction into custom_r so every unit shares one tested copy (see dry-r-functions).
