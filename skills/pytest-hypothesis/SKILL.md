---
name: pytest-hypothesis
license: MIT
user-invocable: true
disable-model-invocation: false
description: >-
  Write, review and migrate pytest suites built on Hypothesis property tests, check test code against idiom rules with test-harness, and measure what each test is worth through mutation testing and replay of past fix commits.
when_to_use: >-
  Use when writing or reviewing pytest tests, replacing pytest.mark.parametrize with @given, designing Hypothesis strategies (composite, recursive, shared, sampling), stateful tests with RuleBasedStateMachine, fixtures and monkeypatch use, assertion helpers or Hypothesis profiles, or when asked whether tests catch real regressions, which tests are redundant, or what mutation score a module has.
compatibility: >-
  Requires uv, git and Python 3.14 or newer. Runs the plugin's test-harness workspace package, which runs the project's tests through the project's own pytest command.
paths:
  - '**/test_*.py'
  - '**/*_test.py'
  - '**/conftest.py'
  - 'tests/**/*.py'
allowed-tools:
  - Bash(uv run --locked --project "${CLAUDE_SKILL_DIR}/../.." --package test-harness test-harness *)
---

# pytest with Hypothesis

A test earns its place by failing when the code is wrong. Properties state a claim over every value of a kind and let Hypothesis search for the counterexample; hand-written case tables stop where the author's imagination did. This skill writes tests that way, checks them with `test-harness check`, and measures them with `test-harness mutants` and `test-harness replay`.

`test-harness` is the `packages/harness` workspace package of this plugin. Run it from the repository under test, so `--root` defaults to it:

```bash
uv run --locked --project "${CLAUDE_SKILL_DIR}/../.." --package test-harness test-harness <command> ...
```

The commands below write `test-harness` for that whole prefix.

## Workflow

1. Read `.property-tests.yaml` at the repository root if it exists. It names the tier folders, the testkit packages, the required Hypothesis profiles, rule overrides and the test command. `assets/property-tests.yaml` is a template.
2. Write or change tests under the rules below. Open the reference file the table at the end names for the shape at hand.
3. Run `test-harness check [paths...]` and fix what it reports. Exit 1 means an error-level rule fired, exit 2 that the command could not run (an invalid config, or a path that does not exist or lies outside the root). `--format json` gives the same findings for parsing.
4. When the task is about test quality, or after writing tests for a module, measure them:
   ```bash
   test-harness mutants --source src/pkg/module.py tests/unit/module
   test-harness replay --grep '^fix' tests/unit
   ```
   Both run in a scratch git worktree that carries the working tree's uncommitted and untracked changes, so they measure the tests as they are on disk and never write to the working tree. `references/test-value.md` explains each column and status, and what a survivor or a missed fix calls for.
5. Report what the checker and the measurements found in plain words: which claims are missing, which tests add nothing, which past bugs would ship again.

## Shape

- Test behaviour, not the current code. Arrangement lives in fixtures and strategies, so the code under test can change without rewriting the test.
- A fixture lives in the narrowest scope that uses it: the test class, then the module, then the nearest `conftest.py`. Fixtures inside a test class are function-scoped; wider scopes are module-level functions or conftest fixtures, because pytest 10 removes scoped fixtures written as methods.
- Fakes over mocks. Inject what the code can take as a parameter.
- `monkeypatch` is for process state the code reads directly (an environment variable, the home folder, a third-party global). Each patch is a context manager in the testkit built on `pytest.MonkeyPatch.context()`; a fixture named for the state it creates enters it, and dependent tests apply the fixture with `@pytest.mark.usefixtures`.
- Test classes do not inherit from each other, except a contract suite shared by several implementations and a `RuleBasedStateMachine`.

## Hypothesis

- `pytest.mark.parametrize`, `pytest.param` and fixtures with `params=` are replaced: a property over a strategy, named boundaries pinned with `@example(...).via('name')`, exact tables as `st.sampled_from` over frozen case dataclasses, implementation matrices as a contract suite.
- Strategies sit as class or module attributes beside the test. Generate valid values directly; a `.filter()` or `assume()` that rejects most draws fails `filter_too_much`.
- A test about an existing item draws it from what the strategy generated (`st.sampled_from(stored)`); fresh values almost never collide.
- `@given` tests take no function-scoped fixtures, built-ins included (`tmp_path`, `capsys`, `caplog`, `monkeypatch`). Build per-example state inside the test or in a helper, or use a session-scoped fixture. A `usefixtures` fixture on a `@given` test runs once for all examples, unseen by the health check.
- Boolean and other `@given` arguments go after `*` in the signature, keyword-only, so the call reads by name.
- State a relation the code must keep: a round trip, idempotence, conservation (`collections.Counter` before and after), agreement with a model, or an independent oracle. Computing the expected value with the code's own algorithm, or comparing a property with itself, proves nothing.
- Run budgets live in profiles registered in the root `conftest.py`; a single test sets `settings` only to suppress a health check it has a reason for. Register `ci` on top of Hypothesis's own profile: `settings.register_profile('ci', parent=settings.get_profile('ci'), ...)`.
- Orchestrators (queues, dispatchers, ledgers) get a `RuleBasedStateMachine` that drives the object and a plain model side by side: one `Bundle` per lifecycle state, `consumes()` to move between them, an `@invariant()` comparing object and model.

## Assertions and helpers

- One claim per `assert`. A collection property collects its failing members into a set and asserts the set is empty, rather than `assert all(...)`, which fails with `False` and names nothing.
- Compare sets, dicts or `Counter`s rather than lists; where order is the behaviour, state it over `itertools.pairwise`.
- Take a value before asserting on it; a state change inside an `assert` disappears under `python -O`.
- A repeated act-and-assert becomes a helper method named for the outcome it proves. An assertion several modules make becomes `assert_<claim>` in the testkit, starting with `__tracebackhide__ = True`, and the root `conftest.py` registers the testkit with `pytest.register_assert_rewrite`.

## References

| File                                    | Read it when                                                                                                                                   |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `references/rules.md`                   | a checker finding needs its idiom or source, or a rule needs disabling (a source of `convention` marks a house rule with no upstream document) |
| `references/fixtures-and-strategies.md` | choosing a built-in fixture, a strategy or a sampling shape                                                                                    |
| `references/patterns.md`                | writing a composite scenario, shared or recursive strategy, oracle table, side-effect fixture, assertion helper or state machine               |
| `references/test-value.md`              | running or reading `mutants` and `replay`                                                                                                      |
| `assets/property-tests.yaml`            | creating a project's `.property-tests.yaml`                                                                                                    |

## Commands

| Command                                                                           | Does                                                                                            |
| --------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `test-harness check [paths...]`                                                   | parses test files with `ast` and applies the bundled rules; with no paths, walks the repository |
| `test-harness rules`                                                              | prints the rule table that `references/rules.md` holds                                          |
| `test-harness mutants --source FILE [--function NAME] [--max-mutants N] TESTS...` | plants single faults in one source file and credits each kill to the tests that failed          |
| `test-harness replay [--commit SHA]... [--grep PATTERN] [--limit N] TESTS...`     | reverses past fix commits and checks the tests fail                                             |

A new rule is an entry in `packages/harness/src/test_harness/idioms/rules.yaml` using one of the matchers listed at its top. `references/rules.md` is the output of `test-harness rules`: regenerate it with `make harness.rules`, never edit it by hand.
