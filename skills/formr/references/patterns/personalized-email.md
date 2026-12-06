# Personalized Email With a Resume Link

*Problem.* A participant receives an email with a salutation based on their data and a
personal link back into the run.

*Application.* Welcome, invitation, and reminder emails in longitudinal and
multisession studies.

## Structure

An intake survey collects the email address and any variable on which the salutation
depends. An optional SkipForward unit bypasses the Email unit when the address is
missing. The Email unit's body uses inline R for the salutation and the placeholder
`{{login_link}}` for the resume link.

## Mechanism

`recipient_field` names the survey item that contains the address (e.g.,
`intake$start_email`) or uses `most recent reported address`. `account_id` must refer to
a configured email account.

## Key R Code

**Email body**

```r
`r ifelse(intake$gender == 2, "Dear Ms.", ifelse(intake$gender == 1, "Dear Mr.", "Hello"))` participant,

thank you for taking part. Your personal link to resume the study at any time:

**{{login_link}}**

This link always returns you to the point where you left off.
```

## Pitfalls

- Email subjects are plain text; inline R (`` `r ...` ``) is evaluated only in the body.
- The placeholder `{{login_link}}` should be used instead of a manually constructed
  link.
- An incorrect `account_id` is a frequent cause of emails that are not sent, without an
  error being visible to participants.
- `formr_connect()` and `formr_raw_results()` are deprecated and should not be used.
