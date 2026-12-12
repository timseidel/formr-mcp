We're piloting an experience-sampling study in formr (run name `repair-esm-pilot`). After an
intake, participants get six pings, two hours apart; each ping is a short survey that stays
open for 30 minutes. Between pings, participants can open their study link at any time to
report a stressful event. At the end they see how many pings they answered and their
average mood.

Our pilot testers report problems:

- Every time they answer a ping, they are immediately shown the stressful-event report,
  although nothing happened.
- One tester who missed a ping was told at the end "You answered 6 of 6 pings", and their
  average mood said "NA".

Please find the causes and fix them. Count a ping as answered when the participant
submitted it; the average mood is over the answered pings, with one decimal (e.g. 3.5).
Keep the existing units at their positions (our team's scripts refer to them); you may add
units in between.
