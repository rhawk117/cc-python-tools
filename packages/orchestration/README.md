# worker-orchestration

The commands behind the plugin's `implementation-loop`, `enforce-conventions` and `upgrade-tests` skills.

- `conventions` records findings from the idiom rules, the test rules and the repository's instruction files, plans the picked fixes and verifies them.
- `suite-audit` records what a test suite should become and plans it as small rewrites.
- `worker-plan` checks a work plan, prints its waves and each worker's brief, and reports files changed outside the plan.

State lives in `.python-agent-tools/` at the root of the repository the commands run on.
