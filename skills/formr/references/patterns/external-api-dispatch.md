# External API Calls From an External Unit

*Problem.* A third-party service is triggered as part of the run, for example, to send
an SMS or to post to a webhook.

*Application.* Experience sampling method (ESM) and diary studies that send reminders by
SMS, and other integrations via HTTP.

## Structure

A Survey unit collects the required input (e.g., a `tel` item). An External unit follows
whose `address` contains R code rather than an HTTP URL; the code calls the external
application programming interface (API) with httr. With `api_end: 0`, formr proceeds
immediately; with `api_end: 1`, it waits for a callback.

## Mechanism

Reusable transformations (phone number normalization, payload construction) are defined
in the run's `custom_r`, so every reminder unit calls the same tested helper function
(see the pattern `dry-r-functions`). Gateway credentials are read from run secrets in
the literal form `.formr$secret_<name>` and are never written into the code.

## Key R Code

**Helper function in custom_r**

```r
# --- in the run's custom_r (Settings > R Functions) ---
# Helper functions receive data as arguments; they cannot access inline R variables.
transform_phone_number <- function(number) {
  digits <- stringr::str_c(unlist(stringr::str_extract_all(number, "[0-9]")), collapse = "")
  loc <- stringr::str_locate(digits, "1[567]")[, 1]
  stringr::str_c("0049", stringr::str_sub(digits, start = loc))
}
```

**Address of the External unit**

```r
# --- in the address of the External unit (R code) ---
# Credentials are read from run secrets in the literal form .formr$secret_<name>.
to_number <- transform_phone_number(last(contact$phone))   # helper defined in custom_r
httr::GET("https://gate1.example.com/sms/sendsms.asp", query = list(
  receiver = to_number, sender = "MyStudy",
  msg = "Please complete today's short survey: https://example.org/run/today",
  id = .formr$secret_sms_id, pw = .formr$secret_sms_pw,
  msgtype = "t", test = "1"))   # "1" = test mode; "0" sends the message
```

## Pitfalls

- An External unit evaluates R code only if `address` is not an HTTP(S) URL.
- The gateway's test mode (`test = "1"`) should remain active until the unit has been
  verified; `"0"` sends messages.
- Secrets are provided only if the code contains `.formr$secret_<name>` literally;
  dynamic access (e.g., with `get()`) does not work.
- Helper functions in `custom_r` cannot access inline R variables; the phone number must
  be passed as an argument.
