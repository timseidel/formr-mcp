Pilot testers of our stress study in formr (run name `repair-stress-feedback`) tell us the
feedback page says "Your score: NaN". The score is computed by `pss_score()`, a function
in the run's custom R code, and it works fine when I run it in R on the downloaded results.
Can you find out what's going on and fix it?

The score is the mean of the four stress questions (each 1 to 5), with question 3
(`stress_3`) reverse-coded, shown with one decimal (e.g. 2.0).
