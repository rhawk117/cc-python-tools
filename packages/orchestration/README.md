# worker-orchestration

The commands behind the plugin's `implementation-loop`, `enforce-conventions` and `upgrade-tests` skills.

- `conventions` records findings from the idiom rules, the test rules and the repository's instruction files, plans the picked fixes in slices of related files and verifies them. A new scan keeps the numbers and verdicts of the recorded findings; `scan --fresh` starts over. Every command follows the files git sees as renamed since the record was saved.
- `suite-audit` carries a test suite upgrade from start to finish and refuses a step whose earlier step is missing. `preflight` checks the project, records the suite's size and time and locks the tests that pin a fixed bug. `scan`, `triage`, `answered`, `add` and `leave` collect the candidates, from the code's shape and from readers. `measure` plants faults and adds the tests that catch nothing of their own. `plan` and `approve` settle the slices and how many lines the suite may grow. `compare` exits 1 when the suite lost a check, a locked test, or got bigger or slower than allowed. `status` prints the next step.
- `worker-plan` checks a work plan, prints its waves and each worker's brief, and compares the repository with the state `start` recorded: `scope` lists files changed outside the plan, committed or not, `behavior` shows commands whose output changed, and `definitions` shows whether code only moved.

State lives in `.python-agent-tools/` at the root of the repository the commands run on.
