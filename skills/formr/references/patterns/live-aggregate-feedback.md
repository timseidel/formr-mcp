# Live aggregate feedback (real-time results + conditional content)

**Problem:** Show participants live aggregate results from all respondents and adapt content to the current majority.

**When to use:** Polls, wisdom-of-crowd demos, content that depends on what everyone else has answered so far.

## Structure

A Survey: the vote item + submit, a `calculate` (`item_max`) returning the current majority, a short auto-submit ('800') to the results page, notes carrying knitr chunks for a live table/plot, notes gated by `showif: current(item_max) == "..."`, then SkipBackward(TRUE) to loop voters.

## How it works

item_max polls all participants and returns the running majority; notes use showif on it for conditional content. Live tables/plots come from a ```{r}``` knitr chunk placed directly in a note label. Items after a submit only run AFTER posting, so the tally includes the just-cast vote.

## Key R

**calculate `item_max`**

```r
library(dplyr)
formr_api_authenticate()

tally <- formr_api_fetch_results(run_name = .formr$run_name, item_names = "item", join = TRUE) |>
  count(item, name = "Count") |> rename(Answer = item)

dog <- sum(tally$Count[tally$Answer == "dog"], na.rm = TRUE)
cat <- sum(tally$Count[tally$Answer == "cat"], na.rm = TRUE)
ifelse(dog > cat, "dog", "cat")  # store as item_max; notes use showif current(item_max) == ...
```

**knitr chunk inside a note label**

````markdown
<!-- A knitr chunk placed directly in a NOTE label renders inline (kable/ggplot both work). -->
```{r warning=FALSE, message=FALSE, error=TRUE, echo=FALSE}
library(dplyr); library(ggplot2)
formr_api_authenticate()
df <- formr_api_fetch_results(run_name = .formr$run_name, item_names = "item", join = TRUE) |>
  count(item, name = "Count") |> rename(Answer = item)
knitr::kable(df)                       # a live table, or:
ggplot(df, aes(as.factor(Answer), Count)) + geom_col(fill = "steelblue") + theme_minimal()
```
````

## Gotchas

- Reach the Endpage only via an admin move_to_position — the SkipBackward(TRUE) otherwise loops forever.
- knitr chunks render in note labels AND in Page/Email bodies; inline `` `r ...` `` works too.
