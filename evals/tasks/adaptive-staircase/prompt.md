Build a short adaptive difficulty study in formr, run name `eval-staircase`. Participants
go through a series of passes, each on its own page. Every pass page shows the current
level as "Level N" and asks one required question, `rating` (multiple choice: 1 = too
easy, 2 = just right, 3 = too hard). The first pass is at level 3. After each answer the
level changes for the next pass: too easy → one level up, too hard → one level down, just
right → same level. Levels go from 1 to 5 only, so the level never goes above 5 or below 1.

Participants stop as soon as they have answered "just right" twice in a row, or after 8
passes, whichever comes first. Then they see a final page that says "Final level: N" (the
level after their last answer has been applied, i.e. the level a next pass would have had)
and "Passes: K" (the number of passes they did), followed by "Stable" if their last two
answers were both "just right", or "Limit reached" otherwise. Build it on my formr server
and make sure it works.
