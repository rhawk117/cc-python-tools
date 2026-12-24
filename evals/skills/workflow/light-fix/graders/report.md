---
type: llm
focus: last_message
---

PASS if the message names the changed source file and test file, gives a separate result for the formatter, the linter, the type checker and the tests, and says whether the new test failed on the old code.
FAIL if any of the four checks has no result, if the checks are summed up as "all checks pass" without naming them, or if the message says nothing about the test failing before the fix.
