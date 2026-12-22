# test-harness

The `test-harness` command behind the plugin's `property-based-testing` skill and `hypothetically` agent.

- `check` applies the idiom rules in `src/test_harness/assets/rules.yaml` to test files.
- `rules` prints the rule table that `skills/agents/property-based-testing/references/rules.md` holds.
- `mutants` plants single faults in one source file and credits each kill to the tests that failed.
- `replay` reverses past fix commits and checks that the tests fail.

A repository configures it with `.property-tests.yaml` at its root.
