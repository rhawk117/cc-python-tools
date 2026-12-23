# python-idioms

The `idiom-check` command behind the plugin's `tasteful-python` skill and `pip-squeak` agent.

- `check` reports hand-rolled Python that a rule in `src/python_idioms/assets/idioms.yaml` names an idiom for.
- `verify` tests every rule against its examples, the generated reference table and the checker's own code.
- `table` prints the reference that `skills/agents/tasteful-python/references/idioms.md` holds.

`schemas/rules.py` defines the rule shape, the catalog loader and, with `services/examples.py`, the example check that `test-harness` shares for its own `rules.yaml`.
