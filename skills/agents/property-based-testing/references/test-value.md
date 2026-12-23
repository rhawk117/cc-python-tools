# Measuring what a test is worth

`test-harness mutants` and `test-harness replay` answer one question: would this test fail if the code were wrong? Both run tests through `mutation.command` in `.property-tests.yaml` (default `uv run pytest`), so they use the project's own environment. In a uv workspace whose root does not depend on its members, set the command to `[uv, run, --all-packages, pytest]`: a plain `uv run` in a fresh worktree installs only the root project, and the tests fail to import the members.

## Where they run

Each command opens a scratch git worktree of `HEAD` through pygit2, then applies the working tree's uncommitted changes and copies its untracked files into it. The measurement sees the code and tests as they are on disk, and the real working tree is never written. Leaving the command prunes the worktree and deletes the branch libgit2 created for it. With the default `uv run pytest`, the first run in a worktree builds its virtual environment from uv's cache.

The command stops with exit code 2, naming the reason, rather than measuring the wrong thing when:

- the working tree's changes cannot be applied to the worktree (a modified binary file, for example); commit or stash them first
- `--source` resolves outside the repository root (relative and absolute paths inside it both work)
- a `--commit` names no commit, or `--root` is not inside a git repository
- `.property-tests.yaml` is malformed, has an unknown key, or sets an empty `mutation.command`

## Mutants

```bash
test-harness mutants --source src/app/intervals.py tests/unit/test_intervals.py
test-harness mutants --source src/app/policy.py --function get_storage_problem \
    --max-mutants 40 tests/unit/policy
```

1. The selected tests run once unmutated and must all pass; otherwise the command stops with exit code 2 and says whether they failed (naming them), timed out, or matched nothing.
2. Each mutant changes one thing: a comparison (`<` to `<=`, `==` to `!=`, `in` to `not in`, `is` to `is not`), an arithmetic operator, `and` to `or`, a boolean constant, an integer constant (`n` to `n + 1`), or a returned value (to `None`). Decorators, class keywords, annotations, docstrings and `return None` are left alone, since changing them rarely changes what a test can observe.
3. The selected tests run against each mutant. Each failing test is credited with the kill.

Every run gets a fresh bytecode cache and Hypothesis storage directory. A mutant that keeps the file size within the same second would otherwise load stale bytecode, and failing examples found against mutants would otherwise reach the project's example database.

### Reading the report

```
mutants: 54	killed: 47	timed out: 0	score: 87%
kills	unique	test
19	6	tests.unit.idioms.test_call_match.TestStrategyCallRules::test_sampled_from_flagged_only_for_sets
0	0	tests.unit.idioms.test_import_map.TestImportMap::test_alias_resolves_to_module
survivors (7):
	line 127: return value -> return None
```

| Column or line | Meaning | What to do |
|---|---|---|
| `kills` | mutants this test failed on | 0 against a file the test is meant to cover means the test checks nothing there; rewrite its claim |
| `unique` | mutants no other selected test failed on | 0 unique kills means the others already cover it; keep it only if it documents a behaviour by name |
| survivors | faults no selected test noticed | each is a missing claim, or an equivalent mutant (see below) |
| timed out | the mutant hung the tests | counted as killed |

A test listed with 0 kills may simply target another file: select only the tests that exercise the source under mutation before reading zeros as dead weight.

`return value -> return None` surviving on a property means the test compares the property with itself: `decode(encode(order)).total == order.total` holds even when `total` is wrong. Compare against an independent computation or a model instead.

### Equivalent mutants

Some mutants cannot change behaviour: `return False` to `return None` where callers only test truthiness, a flipped flag on a default no rule ever omits, a description string no test reads. A survivor is a lead, not a verdict: read the line before writing a test for it.

### Cost

One mutant costs one run of the selected tests. Narrow with `--function`, `--max-mutants`, and a Hypothesis profile in `mutation.hypothesis_profile` that uses fewer examples.

## Replay of fix commits

```bash
test-harness replay --grep '^fix' --limit 20 tests/unit
test-harness replay --commit 4d1d435 tests/unit/test_orders.py
```

`--grep` is a case-insensitive regular expression searched in each commit message, newest first. For each fix commit, the command reverses the fix's non-test changes (test files are those matching `tests.include` in the config) inside a scratch worktree and runs the tests there.

| Status | Meaning |
|---|---|
| `caught` | at least one selected test failed, or hung, with the bug back in place |
| `missed` | the bug came back and every selected test passed: the regression is unguarded |
| `does-not-apply` | later changes touched the same lines, so the fix cannot be reversed cleanly |
| `tests-only` | the commit changed only test files |
| `no-tests-ran` | the selection matched no tests, or collection failed |

A `missed` commit is the strongest signal either command gives: a real bug the project once shipped would ship again. Pin it with `@example(...)` on the property that should have caught it, mark that test `@pytest.mark.regression`, and replay again.
