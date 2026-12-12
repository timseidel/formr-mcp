We want to replicate an experience-sampling experiment in formr (run name `methods-esm-frequency`)
with participants' own smartphones instead of study phones. Below is the procedure as
described in the original paper's Methods (adapted from Eisele et al., 2022, and Ulitzsch et
al., 2025, Psychological Assessment). Please build the whole study in formr so that we can
start piloting it. Where formr can't do exactly what the Methods describe, build the closest
equivalent. When you're done, tell me what you built, how you tested it, and every place where
it deviates from the Methods.

---

**Design.** Participants are randomly assigned, at the start, to one of six conditions in a
2 × 3 between-person design: questionnaire length (short or long) × sampling frequency (3, 6,
or 9 questionnaires per day).

**Baseline.** After informed consent, participants answer baseline questions (age, gender,
study programme, and whether they have taken part in an experience-sampling study before).
Only people aged 18 to 30 who have never taken part in an experience-sampling study are
eligible; everyone else is thanked and told they can't take part. Eligible participants give
an email address for the prompts.

**Experience-sampling period.** The 14-day sampling period starts on the day after the
baseline. Each day, the questionnaires of a participant's frequency condition are spread
semi-randomly across the day: the window from 9:00 to 22:30 is divided into as many equal
blocks as there are questionnaires that day, and each prompt comes at a random time within
its block. After a prompt, participants have 90 seconds to start the questionnaire; a
questionnaire that is not started in time counts as missed.

**Momentary questionnaire.** Every questionnaire (both lengths) contains:

1. Nine momentary affect items ("Right now I feel ..."): happy, relaxed, stressed, sad,
   anxious, irritated, content, tired, energetic; 7-point scale from 1 (not at all) to
   7 (very much).
2. "What were you doing just before the prompt?" (work/study, leisure, chores, travel,
   other).
3. "Are you alone?" (yes/no). If in company: "Who are you with?" (partner, family, friends,
   colleagues/fellow students, strangers; several possible) and "I feel comfortable in
   company" (1-7). If alone: "I feel comfortable alone" and "I would rather be in company"
   (1-7).
4. "Did you miss a prompt since the last questionnaire?" (yes/no; not asked at a day's first
   questionnaire). If yes: "Why did you miss it?" (didn't notice it, was busy, didn't want
   to, other).
5. "I filled in the questions attentively" (1-7), second to last.
6. "How much did this questionnaire disturb you?" (1-7), last.

The long version additionally contains, between part 4 and part 5, 15 more momentary items
(1-7): "I feel lonely", "I feel worried", "I feel guilty", "I feel confident", "I feel
bored", "I am in pain", "I feel hungry", "I am thinking about something unpleasant", "I am
thinking about something pleasant", "My thoughts are racing", "I can concentrate well", "I
would rather be doing something else", "This activity is difficult", "I am good at this
activity", "I find this activity enjoyable".

**Attention check.** On days 3, 6, 9, and 12, one questionnaire of the day (chosen at random)
contains an extra item: "Think back about what you were doing just before the prompt. Please
select 'Not at all'." (1-7).

**Follow-up and reward.** After day 14, participants complete a short follow-up questionnaire
(overall burden of the study, 1-7; open comments). At the end they see their reward: €40,
€60, or €80 for 3, 6, or 9 questionnaires per day. Participants are told in advance that the
reward can be lowered if they answer too few questionnaires, but not the threshold: the full
reward requires answering more than a third of their questionnaires; otherwise the reward is
halved.
