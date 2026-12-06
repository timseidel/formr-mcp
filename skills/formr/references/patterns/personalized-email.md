# Personalized email with inline-R greeting and resume link

**Problem:** Email a participant with a greeting adapted to their data and a personal link back into the run.

**When to use:** Welcome / invitation / reminder emails in longitudinal or multi-session studies.

## Structure

An intake Survey collecting the address (+ any variable the greeting depends on), an optional SkipForward that skips the Email when the address is missing, then an Email whose body uses inline R for the salutation and the {{login_link}} placeholder for the resume link.

## How it works

recipient_field names the survey item holding the address (e.g. intake$start_email, or 'most recent reported address'). account_id must be a real configured email account.

## Key R

**Email body**

```r
`r ifelse(intake$gender == 2, "Dear Ms.", ifelse(intake$gender == 1, "Dear Mr.", "Hello"))` participant,

thanks for taking part. Your personal link to resume the study at any time:

**{{login_link}}**

This link always returns you to exactly where you last left off.
```

## Gotchas

- Email SUBJECTS are plaintext — inline R (`` `r ...` ``) only works in the BODY.
- Use the {{login_link}} placeholder; don't hand-build the link.
- A wrong account_id is a common silent failure.
- Don't use formr_connect()/formr_raw_results() — deprecated.
