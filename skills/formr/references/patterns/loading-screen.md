# Loading Screen for Slow R Code

*Problem.* A slow calculate item delays the delivery of its page, so participants see an
unresponsive browser and may discontinue.

*Application.* Calculate items that evaluate slow R code (API requests, model fitting,
balancing) and require a waiting message during the computation.

## Structure

One Survey unit is divided into two pages by a hidden automatic submit. Page 1 contains
a waiting message (a note item) and a submit item with the class `hidden` and
`type_options` `"1"` (automatic submission after approximately 1 ms). Page 2 contains
the slow calculate item, followed by a completion note and a regular submit item.

## Mechanism

A calculate item is evaluated on the server while its page is requested, and formr
delays the response until the evaluation is complete. If the calculate item is on the
same page as the waiting message, the page cannot be displayed before the computation
has finished. When the calculate item is placed on Page 2 behind an automatic submit,
the browser continues to display Page 1 with the waiting message while Page 2 is
computed.

## Key R Code

## Pitfalls

- The automatic submit item requires the class `hidden` and `type_options` as a string
  (`'1'`); any small value works.
- The waiting message must be placed on the page before the calculate item, never on the
  same page.
