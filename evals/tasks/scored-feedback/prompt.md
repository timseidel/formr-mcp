I need a short stress questionnaire with personal feedback in formr, run name
`eval-feedback`.

Participants rate six statements about the last month on a 1–5 scale (1 = never,
5 = very often), items `stress_1` to `stress_6`, stored as 1–5. `stress_3` and `stress_5`
are positively worded, so they have to be reverse-coded for the score. `stress_6` is
optional; all other questions are required. On the same page they give their age (number
item `age`) and say whether they would like tips for dealing with stress (`support`:
1 = yes, 0 = no). On the next page, only people who want tips are asked which topic they'd
like tips on (text item `tips_topic`, required for them); everyone else must not see this
question.

The stress score is the mean of the six items after reverse-coding, rounded to one decimal.
If someone skipped `stress_6`, the score is the mean of the five items they answered.

People with a score of 3.5 or higher answer one more question, whether we may contact
them about a support offer (`contact_ok`: 1 = yes, 0 = no). Everyone ends on a final
feedback page that shows "Your stress score: X.X" (always with one decimal, e.g.
"Your stress score: 2.0") and then says "High stress" (score 3.5 or higher) or
"Low stress" (below 3.5).

Build it on my formr server and make sure it works.
