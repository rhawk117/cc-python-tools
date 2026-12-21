# python-idioms

The `idiom-check` command behind the plugin's `python-design` skill and `python-worker` agent.

- `check` reports hand-rolled Python that a rule in `src/python_idioms/idioms.yaml` names an idiom for.
- `verify` tests every rule against its examples, the generated reference table and the checker's own code.
- `table` prints the reference that `skills/python-design/references/idioms.md` holds.
