# Loading screen for heavy R computation

**Problem:** A heavy calculate item hangs a page on its GET request, so participants stare at a frozen browser and drop out.

**When to use:** Any time a calculate runs slow R (API calls, model fitting, balancing) and you want a 'please wait' message shown DURING the work.

## Structure

One Survey split into two pages by a hidden auto-submit. Page 1: a 'please wait' note + a submit with class 'hidden' and type_options "1" (~1 ms auto-submit). Page 2: the heavy `calculate` item, then a 'done' note + a normal submit.

## How it works

A calculate runs server-side during the GET that renders ITS page; formr holds the response until it returns. If the calculate shares a page with the wait message, the page can't paint until the work is done. Splitting it onto page 2 behind a ~1 ms auto-submit means the browser keeps page 1 (the wait message) painted while page 2 — carrying the calculate — is computed.

## Key R

## Gotchas

- The auto-submit submit needs class 'hidden' and a STRING type_options ('1'); any small value works.
- Put the wait note on the page BEFORE the calculate, never the same page.
