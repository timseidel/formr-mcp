# Live Aggregate Feedback

*Problem.* Participants are shown aggregated results of all respondents in real time,
and content is adapted to the current majority answer.

*Application.* Polls, wisdom-of-crowds demonstrations, and content that depends on the
answers given so far.

## Structure

A Survey unit (here named `poll`) contains the response item and a submit item, a calculate item
(`item_max`) that returns the current majority answer, a brief automatic submit
(`'800'`) leading to the results page, note items with knitr chunks for a live table or
plot, and note items with showifs such as `current(item_max) == "..."`. A SkipBackward
unit with the condition `TRUE` returns respondents to the start.

## Mechanism

`item_max` retrieves the answers of all participants and returns the current majority;
note items use it in their showifs to display conditional content. Live tables and
plots are produced by a knitr chunk placed in a note label. Items after a submit item
are evaluated only after the page has been submitted, so the tally includes the answer
just given: The API returns saved answers, also of participants who have not finished.

## Key R Code

**calculate `item_max`**

```r
library(dplyr)
formr_api_authenticate()

# surveys = "poll" keeps the item name unchanged (see pitfalls).
tally <- formr_api_fetch_results(run_name = .formr$run_name, surveys = "poll", item_names = "item") |>
  count(item, name = "Count") |> rename(Answer = item)

dog <- sum(tally$Count[tally$Answer == "dog"], na.rm = TRUE)
cat <- sum(tally$Count[tally$Answer == "cat"], na.rm = TRUE)
ifelse(dog > cat, "dog", "cat")  # stored as item_max; notes use showif current(item_max) == ...
```

**knitr chunk in a note label**

````markdown
<!-- A knitr chunk in a note label is rendered inline (kable and ggplot both work). -->
```{r warning=FALSE, message=FALSE, error=TRUE, echo=FALSE}
library(dplyr); library(ggplot2)
formr_api_authenticate()
df <- formr_api_fetch_results(run_name = .formr$run_name, surveys = "poll", item_names = "item") |>
  count(item, name = "Count") |> rename(Answer = item)
knitr::kable(df)                       # a live table, or:
ggplot(df, aes(as.factor(Answer), Count)) + geom_col(fill = "steelblue") + theme_minimal()
```
````

## Pitfalls

- `surveys` must name this survey. Without it, the result contains every survey of the
  run, and as soon as the run has a second survey (e.g., a consent survey), the column is
  renamed to `item_poll` and `count(item)` fails.
- The Endpage can be reached only through an administrator action
  (`move_to_position`); otherwise, the SkipBackward unit with the condition `TRUE`
  repeats indefinitely.
- knitr chunks are rendered in note labels and in Page and Email bodies; inline
  `` `r ...` `` expressions are also supported.
