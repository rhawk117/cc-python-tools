# worker-orchestration

The commands behind the plugin's `implementation-loop`, `enforce-conventions` and `upgrade-tests` skills.

- `conventions` records findings from the idiom rules, the test rules and the repository's instruction files, plans the picked fixes in slices of related files and verifies them. A new scan keeps the numbers and verdicts of the recorded findings; `scan --fresh` starts over. Every command follows the files git sees as renamed since the record was saved.
- `suite-audit` records what a test suite should become and plans it as small rewrites.
- `worker-plan` checks a work plan, prints its waves and each worker's brief, and compares the repository with the state `start` recorded: `scope` lists files changed outside the plan, committed or not, `behavior` shows commands whose output changed, and `definitions` shows whether code only moved.

State lives in `.python-agent-tools/` at the root of the repository the commands run on.
