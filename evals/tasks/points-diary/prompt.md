Set up a 5-day step-count diary with points in formr, run name `eval-points`. An intake
survey asks for a nickname (`nickname`, text). Then, on each of the next 5 days, a diary
opens at 08:00 (the first one on the morning after the intake) and asks how many steps
the participant walked yesterday (`steps`, a number from 0 to 50000, required).

Points: 10 points for every full 1000 steps (5400 steps give 50 points, 999 give 0).
On top of that, participants who reach at least 5000 steps on 3 days in a row get a
one-time streak bonus of 100 points. It counts only once, even if the streak goes on
longer, and it is part of the total from the day the streak is completed.

After each of the first 4 diaries, the page participants see while they wait for the next
day's diary says "Day D: X points, total T" (D = the day number, X = that day's points
from steps, T = all points so far including any bonus), for example
"Day 2: 50 points, total 120". After the 5th diary, the final page shows the same line for
day 5, then "Well done, NICKNAME! Total: T points" (with their nickname), then either
"Streak bonus earned" or "No streak bonus". Build it on my formr server and make sure it
works.
