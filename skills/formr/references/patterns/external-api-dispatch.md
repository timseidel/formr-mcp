# Call an external API (e.g. SMS) from an External unit

**Problem:** Trigger a third-party service — send an SMS, post to a webhook — as part of the run.

**When to use:** ESM/diary studies that text reminders, or any external HTTP integration.

## Structure

A Survey collecting the input (e.g. a tel item), then an External unit whose `address` is R code (not an http URL) that calls the API with httr. api_end: 0 = fire-and-forget; 1 = wait for callback.

## How it works

Factor the reusable transform (phone normalisation, payload building) into the run's custom_r so every reminder unit calls one tested helper. Read gateway credentials from run SECRETS via the literal .formr$secret_<name> form — never hardcode them. See custom-r-and-secrets.

## Key R

**helper in custom_r (DRY)**

```r
# --- put this in the run's custom_r (Settings -> R Functions) ---
# Helpers must take their data as ARGUMENTS — custom_r functions cannot see inline-R variables.
transform_phone_number <- function(number) {
  digits <- stringr::str_c(unlist(stringr::str_extract_all(number, "[0-9]")), collapse = "")
  loc <- stringr::str_locate(digits, "1[567]")[, 1]
  stringr::str_c("0049", stringr::str_sub(digits, start = loc))
}
```

**External unit address**

```r
# --- in the External unit's address (R code) ---
# Credentials come from run SECRETS as the literal .formr$secret_<name> form.
to_number <- transform_phone_number(last(contact$phone))   # helper lives in custom_r
httr::GET("https://gate1.example.com/sms/sendsms.asp", query = list(
  receiver = to_number, sender = "MyStudy",
  msg = "Please complete today's short survey: https://example.org/run/today",
  id = .formr$secret_sms_id, pw = .formr$secret_sms_pw,
  msgtype = "t", test = "1"))   # "1" = dry-run; "0" actually sends
```

## Gotchas

- External runs R only when `address` is NOT an http(s) URL.
- Keep test="1" (dry-run) until verified; "0" actually sends.
- Secrets are injected only if the code literally contains .formr$secret_<name> (no dynamic get()).
- custom_r helpers can't see inline-R variables — pass the phone number in as an argument.
