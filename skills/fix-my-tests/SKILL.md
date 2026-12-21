---
name: fix-my-tests
description: Upgrades a Python test suite from start to finish. It asks how angry the user is at the suite, what they have noticed and how deep to go, reads the repository's CLAUDE.md files and rules for its testing conventions, finds where Hypothesis properties and state machines fit (parametrize tables, example clusters, round-trip pairs, stateful classes) and which tests are dead weight by mutation testing, plans the change as tiny slices, and has this plugin's worker agents carry it out one slice at a time, checking the plan, the scope and the mutation score along the way.
when_to_use: When asked to upgrade, modernize, slim down or clean up a test suite, move tests to property-based testing or Hypothesis, find redundant, brittle or useless tests, add state-machine tests, or raise a mutation score, for a folder or a whole suite.
argument-hint: "[source and test paths]"
user-invocable: true
disable-model-invocation: false
allowed-tools:
  - Bash(suite-audit *)
  - Bash(test-harness *)
  - Bash(worker-plan *)
  - Bash(uv run pytest *)
compatibility: Needs uv and git. Runs this plugin's suite-audit, test-harness and worker-plan, and dispatches its python-reader, test-rewriter, property-test-writer and python-worker agents.
---

# Fix my tests

The workers see only their brief. Each changes one thing in one file and stops at the first thing it would have to guess, and test-rewriter is a Haiku model. So you work everything out first, in the plan: the claim, the strategy, the cases to pin, the tests to delete. The tools find and measure; you judge; the workers type.

## Tools

This plugin's `bin/` tools are on the Bash tool's PATH while the plugin is enabled: run them by name, from inside the repository. State lives in `.python-agent-tools/` at its root, a folder that ignores itself in git.

| Command | Does |
| --- | --- |
| `suite-audit scan [PATHS]` | numbers parametrize tables, example clusters, round-trip pairs and state-machine candidates, and maps the instruction files that govern the scope; exit 1 means open candidates |
| `test-harness mutants --source MODULE --max-mutants 40 --format json TESTS` | plants faults in one module and credits each kill to the tests that caught it |
| `test-harness replay --grep '^fix' TESTS` | reverses past fix commits and checks the tests fail |
| `suite-audit worth REPORT...` | adds dead weight from saved mutants reports: tests the suite can lose, all together, and still catch every fault it catches now |
| `suite-audit add --path P --line N --rule RULE --message TEXT --subject NAME...` | records a candidate found by reading; `--rule property` for an invariant, model or metamorphic relation |
| `suite-audit leave N... --reason TEXT` | sets candidates aside |
| `suite-audit report` | prints the candidates and the instruction files |
| `suite-audit plan --pick EXPR` | writes `.python-agent-tools/plan.yaml` as tiny slices |
| `worker-plan check`, `start`, `brief SLICE`, `scope [--slice SLICE]` | validates, baselines, briefs and scope-checks the plan |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Ask how it feels

Before reading any code, ask with AskUserQuestion, in one call, whatever the request has not already answered:

- **How angry are you at this test suite?** Calm, Annoyed or Furious.
- **What have you noticed?** Several may apply: slow, flaky, breaks on every refactor, misses real bugs. The user may type their own.
- **How deep should I go?** Quick, Standard, Deep or Scorched.

Keep the answers in view until the final report. Anger sets how ruthless the plan is; depth sets how much you read and measure. Neither skips the plan approval in step 6.

A borderline candidate holds but buys little: a table that is nearly the specification, a machine with one mutating method, a round trip over a domain too narrow to matter.

| Anger | Offered as the pick in step 5 | A borderline candidate | Dead weight |
| --- | --- | --- | --- |
| Calm | only the candidates tied to what they noticed | left, with the reason | listed, not picked |
| Annoyed | every candidate that holds | left, with the reason | picked |
| Furious | every candidate that holds | kept | picked |

| Depth | Scope | Measured | Looked for |
| --- | --- | --- | --- |
| Quick | the files they named, or the tests behind what they noticed | the modules behind missed bugs, before reading; the modules whose tests the plan changes, before and after | tables and example clusters; nothing is deleted, so no dead weight and no brittle-test deletions |
| Standard | the folder or package in scope | the source modules they named, or up to five whose tests are in scope | adds dead weight and round trips |
| Deep | the whole suite in scope | every source module in scope, plus `replay` | adds state machines, and properties found by reading |
| Scorched | the whole suite in scope | every module at `--max-mutants 150`, plus `replay` | adds a property for every module with survivors, and a shared fixture for setup repeated across files |

What they noticed tells you where to look first, and each item gets its own line in the final report:

| Noticed | Look for | Fix as |
| --- | --- | --- |
| slow | `uv run pytest -q --durations=15 TESTS`; long example clusters, large tables, dead weight | rewrites and deletions; a Hypothesis profile change is config, so ask first |
| flaky | run the scoped tests three times and compare; then shared state, wall-clock time, unseeded randomness, test order, Hypothesis `deadline` errors | a `property-test-writer` slice for that test's module, added to the plan by hand in the format `${CLAUDE_PLUGIN_ROOT}/skills/delegate-to-workers/references/plan-format.md` gives, its behavior naming the cause and the fix |
| breaks on every refactor | asserts on private attributes, mocks of internal helpers, `assert_called_with` on collaborators, exact reprs | `add --rule property` against the public function the test should make a claim about; in step 6, add a `test-rewriter` slice by hand that deletes the brittle tests, with the property's slice in its `after` |
| misses real bugs | survivors from `mutants`, and from Deep up the fix commits `replay` lets through | properties that kill the survivors |

## 2. Settle the scope and the ground

1. Take the source package and its tests from the request; ask with AskUserQuestion when neither is named.
2. Run the suite with `uv run pytest -q`. Mutation testing needs a green suite: when it is red, report the failures and stop.
3. Run `test-harness check` on the tests. When the repository has no `.property-tests.yaml` and the suite's layout or Hypothesis profiles differ from the test-harness defaults, ask the user whether to add a config that matches the suite or to change the suite. Do this before planning: properties need profiles in the root `conftest.py`.
4. When Hypothesis is not a dev dependency, ask the user to approve adding it. The workers never add dependencies.

## 3. Read the instruction files

Run `suite-audit scan PATHS` and read every instruction file its report lists, with the files they `@import`, up to four hops. The report says which files each one governs. Note what they say about tests: the test command, layout and naming, markers, fixtures, mocking, whether Hypothesis or parametrize is preferred, coverage gates.

- A convention that changes what a slice must write goes into that slice's behavior.
- A convention that rules out a kind of change (keep parametrize tables, never delete tests, no new dev dependencies) sets those candidates aside with `leave`, naming the file in the reason.
- When two instruction files disagree, or one disagrees with what the user asked for in step 1, ask the user which wins, naming both. Claude Code loads every governing CLAUDE.md and rule together, so neither overrides the other on its own.

## 4. Measure

At Quick, run only 4.1: now for the modules behind missed bugs, and for the modules whose tests the pick changes once the pick is made in step 5.

1. Run `mkdir -p .python-agent-tools/worth`. For each source module the depth measures, list the tests that exercise it (dispatch `python-agent-tools:python-reader`, or search for the module's imports), then save its mutation report:
   ```sh
   test-harness mutants --source src/pkg/cart.py --max-mutants 40 --format json \
     tests/unit/cart > .python-agent-tools/worth/before-src-pkg-cart.json
   ```
   Use `--max-mutants 150` at Scorched, and the same count again when you measure after. Mutation runs are slow. Run modules one at a time.
2. From Standard up, `suite-audit worth .python-agent-tools/worth/before-*.json`.
3. At Deep and Scorched, `test-harness replay --grep '^fix' TESTS`, and note each fix commit the tests let through.

These reports are the before picture; keep them.

## 5. Read the suite by hand and ask

The scan finds shapes; it does not know what the code means. Dispatch `python-agent-tools:python-reader` in parallel, one question per dispatch, for example:

- "What does each test in tests/unit/test_cart.py assert, and with which inputs?"
- "Which public methods of Cart in src/pkg/cart.py change which attributes, and which only read them?"
- "Where is decode_order called, and what inputs reach it?"

Judge every candidate with `references/finding-properties.md`, starting with what the user noticed. Set aside with `leave` what does not hold, and what the depth table does not look for, giving the depth as the reason. From Deep up, and at any depth for what the user noticed, record what the scan cannot see, such as invariants, model comparisons and metamorphic relations, with `add --rule property`, its `--path` the source file and one `--subject` per function or class the property is about. `add` refuses a candidate that names the wrong number of subjects or the wrong kind of file, and says which.

Run `suite-audit report` and show it unchanged. List the dead weight by test name, because approving the plan approves deleting them. Ask with AskUserQuestion, with the pick the anger table gives as the first option, then everything open (`all`), then none. The user can type numbers, ranges or rules instead.

## 6. Plan

1. `suite-audit plan --pick EXPR`. A dead test that a picked rewrite replaces is left to the rewrite.
2. Write every `FILL IN` in `.python-agent-tools/plan.yaml`, from the reader's facts and the instruction files, as `references/tiny-slices.md` describes.
3. Split any slice that reference calls too big, and add a `python-worker` slice first for anything several slices share, such as a strategy module or a conftest fixture.
4. `worker-plan check` until it prints the waves.
5. Show the waves, and the deletions by name. Ask with AskUserQuestion to run it, adjust it, or stop. Approval covers the deletions.
6. `worker-plan start`, then run the plan to the end without checking in, except for decisions only the user can make.

## 7. Run the waves

For each slice, run `worker-plan brief SLICE` and hand its output unchanged to its agent: `python-agent-tools:test-rewriter`, `python-agent-tools:property-test-writer` or `python-agent-tools:python-worker`. Slices on the same file wait on each other, so a wave never puts two workers on one file. After each slice:

1. Rerun the commands its report lists under `## Checks`.
2. `worker-plan scope --slice SLICE`.
3. Read `git diff` of its file against the slice's behavior.

Handle reports with `${CLAUDE_PLUGIN_ROOT}/skills/delegate-to-workers/references/worker-reports.md`. A slice blocked on an unclear claim is your writing to fix: rewrite the behavior and dispatch it again.

## 8. Measure again and report

1. Rerun step 4.1 for every module whose tests changed, saving `after-*.json` beside the before reports.
2. Compare killed mutants per module. Fewer kills after the change means a rewrite or deletion dropped a claim. Find the slice from the survivors' lines and `git diff`, then dispatch it again with the survivor in the behavior.
3. `uv run pytest -q` and `test-harness check` on the whole suite, then `worker-plan scope`. When they noticed slow tests, rerun `--durations=15` too.

Report in plain words:

- **Asked for**: the anger, depth and what they noticed, as answered.
- **What you noticed**: each item from step 1, and what changed for it or why nothing did.
- **Score**: killed mutants per module, before and after.
- **Changed**: tables and clusters rewritten as properties, properties and machines added, tests deleted by name.
- **Instruction files**: the conventions that shaped the plan, and any conflict the user settled.
- **Open**: blocked slices and the question each still needs.
- **Source bugs**: inputs Hypothesis found that break the code, or none.
