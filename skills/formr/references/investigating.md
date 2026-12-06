# Investigating how formr behaves

When the references don't settle a question ("does a Wait expire relative to the last
survey or the run start?", "what's in `survey_unit_sessions` after a loop?"), get the
answer from the source of truth, in this order:

1. **Run it.** Build a minimal run that isolates the question, upload it, and walk it with
   `run_scenarios` or `test_session` (`history` shows every unit visit with iteration,
   expiry and result). Use the local sandbox for timing and database questions
   (references/testing.md). Observed behaviour beats any reading of code.
2. **Read the source.** Get a local copy and grep it, rather than browsing GitHub:

   ```bash
   uvx formr-mcp source formr        # the R package (first(), current(), time_passed(), …)
   uvx formr-mcp source formr.org    # the server (application/, templates/, sql/)
   ```

   Each prints the path of a shallow copy in a shared cache (`~/.cache/formr-mcp/src/`).
   Mind the version: `formr-mcp doctor` shows the server's formr version if the server
   reports it. The public server repository can lag behind what servers run (newer
   versions may not be public yet); `source formr.org` warns when its copy is older, and
   `FORMR_SERVER_SOURCE=<path>` points it at a checkout of the right version if the user
   has one. Pin a release with `--ref <tag>`. Useful entry points in formr.org:
   `application/Model/RunSession.php` (execution), `application/Model/RunUnit/*.php` (one
   class per unit type), `application/Model/UnitSession.php` (`getRunData`: which data
   frames R sees), `application/Api/V1/` (the API).
3. **Write down what you learned.** Put a short note in the project (for example
   `notes/formr-behaviour.md`: version, question, minimal run, result) so the next session
   doesn't have to find out again. If it contradicts these references, tell the user.

Don't reason from memory about formr internals when a five-minute experiment can settle it.
