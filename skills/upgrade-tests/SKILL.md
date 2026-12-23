---
name: upgrade-tests
description: >-
  Upgrades a Python test suite from start to finish. It asks what is wrong with the suite and how
  deep to go, reads the repository's CLAUDE.md files and rules for its testing conventions, finds
  where Hypothesis properties and state machines fit (parametrize tables, example clusters,
  round-trip pairs, stateful classes) and which tests are dead weight, by mutation testing and by
  fanning parallel snake-eyes agents out over every test file and source module, plans the change as
  tiny slices, and has this plugin's worker agents carry it out a few slices at a time, checking
  the plan, the scope and the mutation score along the way.
when_to_use: >-
  When asked to upgrade, modernize, slim down or clean up a test suite, move tests to property-based
  testing or Hypothesis, find redundant, brittle or useless tests, add state-machine tests, or raise
  a mutation score, for a folder or a whole suite.
argument-hint: "[source and test paths]"
user-invocable: true
disable-model-invocation: false
allowed-tools:
  - Bash(suite-audit *)
  - Bash(test-harness *)
  - Bash(worker-plan *)
  - Bash(uv run pytest *)
  - Write
compatibility: >-
  Needs uv and git. Runs this plugin's suite-audit, test-harness and worker-plan, and dispatches its
  snake-eyes, hypothetically and pip-squeak agents.
---

# Upgrade tests

The workers see only their brief. Each changes one thing in one file and stops at the first thing it would have to guess. So you work everything out first, in the plan: the claim, the strategy, the cases to pin, the tests to delete. The tools find and measure; readers report what the code and tests do; you judge; the workers type.

This skill edits no code or tests itself: beyond the config and dependency the user approves in step 2, you write only under `.python-agent-tools/`. Write is for those files and that approved config only; the skill sets no `disallowed-tools`, so this rule is stated here and holds for you.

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
| `worker-plan project`, `check`, `start`, `brief SLICE...`, `scope [--slice SLICE]` | prints the project's check commands; validates, baselines, briefs and scope-checks the plan |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Ask what is wrong

Run `worker-plan project` first. When it exits with an error, stop and give the user its message. Otherwise keep the check commands it prints and any `missing: KIND` line.

Then, before reading any code, ask with AskUserQuestion, in one call, whatever the request has not already answered:

- **What is wrong with this suite?** Several may apply: slow, flaky, breaks on every refactor, misses real bugs. The user may type their own.
- **How deep should I go?** Quick, Standard or Deep.
- **Which conventions?** Recommended first, one sentence each:
  - `plugin-where-silent`: the project's instruction files decide wherever they speak, and this plugin's rules decide where they are silent.
  - `project`: only the project's instruction files decide; this plugin's rules are not applied.
  - `plugin`: this plugin's rules decide.

Never take the conventions answer from an earlier `plan.yaml`.

Depth sets how much gets read and measured. It never skips the plan approval in step 6.

| Depth | Scope | Measured | Looked for |
| --- | --- | --- | --- |
| Quick | the files they named, or the tests behind what they noticed | the modules behind missed bugs, before reading; the modules whose tests the plan changes, before and after | tables and example clusters; nothing is deleted, so no dead weight and no brittle-test deletions |
| Standard | the folder or package in scope | the source modules they named, or up to five whose tests are in scope | adds dead weight and round trips |
| Deep | the whole suite in scope | every source module in scope, plus `replay` | adds state machines, properties found by reading, a property for every module with survivors, and a shared fixture for setup repeated across files |

What they noticed tells you where to look first, and each item gets its own line in the final report:

| Noticed | Look for | Fix as |
| --- | --- | --- |
| slow | `uv run pytest -q --durations=15 TESTS`; long example clusters, large tables, dead weight | rewrites and deletions; a Hypothesis profile change is config, so ask first |
| flaky | run the scoped tests three times and compare; then shared state, wall-clock time, unseeded randomness, test order, Hypothesis `deadline` errors | a `hypothetically` slice for that test's module, added to the plan by hand in the format `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/plan-format.md` gives, its behavior naming the cause and the fix |
| breaks on every refactor | asserts on private attributes, mocks of internal helpers, `assert_called_with` on collaborators, exact reprs | `add --rule property` against the public function the test should make a claim about; in step 6, add a `hypothetically` slice by hand that deletes the brittle tests, with the property's slice in its `after` |
| misses real bugs | survivors from `mutants`, and at Deep the fix commits `replay` lets through | properties that kill the survivors |

## 2. Settle the scope and the ground

1. Take the source package and its tests from the request; ask with AskUserQuestion when neither is named.
2. Run the suite with `uv run pytest -q`. Mutation testing needs a green suite: when it is red, report the failures and stop.
3. Unless the conventions choice is `project`, which skips this item, run `test-harness check` on the tests. When the repository has no `.property-tests.yaml` and the suite's layout or Hypothesis profiles differ from the test-harness defaults, ask the user whether to add a config that matches the suite or to change the suite. Do this before planning: properties need profiles in the root `conftest.py`.
4. When Hypothesis is not a dev dependency, ask the user to approve adding it. The workers never add dependencies.

## 3. Read the instruction files

Run `suite-audit scan PATHS` and read every instruction file its report lists, with the files they `@import`, up to four hops. The report says which files each one governs. Note what they say about tests: the test command, layout and naming, markers, fixtures, mocking, whether Hypothesis or parametrize is preferred, coverage gates.

- A convention that changes what a slice must write goes into that slice's behavior.
- A convention that rules out a kind of change (keep parametrize tables, never delete tests, no new dev dependencies) sets those candidates aside with `leave`, naming the file in the reason.
- Where an instruction file and the plugin's rules conflict, the instruction file wins under `plugin-where-silent` and the plugin's rules win under `plugin`, so do not ask about it.
- When two instruction files disagree, or one disagrees with what the user asked for in step 1, ask the user which wins, naming both. Claude Code loads every governing CLAUDE.md and rule together, so neither overrides the other on its own.

## 4. Measure and read

Write every reader question as `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/reader-questions.md` describes, and dispatch `python-agent-tools:snake-eyes` in parallel, one question per dispatch.

**First round**, one reader per source module in scope: "Which test files exercise this module, directly or through a caller, and through which public names?" The answers are the test paths for the mutation runs.

**Then measure.** Mutation runs are slow, so run them in the background, one module at a time, and read while they go. They use a scratch worktree, so readers do not disturb them.

1. `mkdir -p .python-agent-tools/worth`, then for each module the depth measures:
   ```sh
   test-harness mutants --source src/pkg/cart.py --max-mutants 40 --format json \
     tests/unit/cart > .python-agent-tools/worth/before-src-pkg-cart.json
   ```
   Use the same count when you measure after. At Quick, measure only the modules behind missed bugs now, and the modules whose tests the pick changes once the pick is made in step 5.
2. From Standard up, `suite-audit worth .python-agent-tools/worth/before-*.json`.
3. At Deep, `test-harness replay --grep '^fix' TESTS`, and note each fix commit the tests let through.

These reports are the before picture; keep them.

**Second round**, while the measurements run. The scan finds shapes; it does not know what the code means, and these answers do:

| One reader per | Ask |
| --- | --- |
| test file in scope | "For each test: its name and line, the call it makes, the inputs, and what it asserts. Which tests differ only in their input values?" |
| source module in scope | "For each public function and method: what it takes and returns, what state it changes, which inputs it rejects, and any bound or rule its code or docstring states." |
| round-trip pair or state-machine candidate from the scan | "Which inputs does the pair accept, and where does either side drop or change information?" or "Which methods change which attributes, and which calls fail in which state?" |
| test file, when they said it breaks on every refactor | "Which tests assert on private attributes, exact reprs or `assert_called_with`, or patch the package's own functions?" |
| test file, when they said flaky or slow | "Which tests read the clock, sleep, draw unseeded random values, share module state, or touch the network or disk?" |

At Quick, send only the rows for the files in scope and what they noticed. When the round comes to more than about thirty readers, tell the user the count and offer a narrower scope first.

**Third round**, once the reports are in, one reader per module with survivors: "For each of these changed lines, what input would make the original and the changed code give different results?" Each answer is a property's claim, or a pin.

## 5. Judge and ask

Judge every candidate with `references/finding-properties.md`, starting with what the user noticed, and open the lines behind any claim you keep. Set aside with `leave` what does not hold, what holds but buys little (a table that is nearly the specification, a machine with one mutating method, a round trip over a domain too narrow to matter), and what the depth table does not look for, giving the depth as the reason. With `project`, also set aside a candidate the project's test rules or existing patterns speak against. At Deep, and at any depth for what the user noticed, record what the scan cannot see, such as invariants, model comparisons and metamorphic relations, with `add --rule property`, its `--path` the source file and one `--subject` per function or class the property is about. `add` refuses a candidate that names the wrong number of subjects or the wrong kind of file, and says which.

Before offering a dead test for deletion, dispatch one reader per file that holds any: "What does each of these tests check that no other test in these files checks?" Keep a test whose answer names a behavior, and measure any other module it turns out to exercise.

Run `suite-audit report` and show it unchanged. List the dead weight by test name, because approving the plan approves deleting them. Ask with AskUserQuestion: everything open (`all`) first, then only what is tied to what they noticed, then none. The user can type numbers, ranges or rules instead.

## 6. Plan

1. `suite-audit plan --pick EXPR`. A dead test that a picked rewrite replaces is left to the rewrite.
2. Write every `FILL IN` in `.python-agent-tools/plan.yaml`, from the readers' facts and the instruction files, as `references/tiny-slices.md` describes.
3. `worker-plan check` refuses a test slice with no `module`. For each one, dispatch one `python-agent-tools:snake-eyes` for its test file, "Which source modules does this file test, and which of them does each test call?", and set `module` from the answer; when it tests several, keep the module the slice's tests call.
4. Split any slice that reference calls too big, and add a `pip-squeak` slice first for anything several slices share, such as a strategy module or a conftest fixture.
5. Add to `plan.yaml` the keys that `suite-audit plan` does not write: `conventions`, the choice from step 1 (under `project`, also take the `test-harness check` and mutation-run clauses out of every `done_when`, because the worker runs neither); `check_commands`, as `worker-plan project` printed them, each written as `cd 'FOLDER' && COMMAND` when its `project folder:` line names a folder other than the repository root, because workers start at the repository root; and `stages`, which is `[tests]`, or `[build, tests]` when the plan has `pip-squeak` slices. Add `repository_tests` when tests outside the scope cover the same files.
6. `worker-plan check` until it prints the waves.
7. Show the waves, and the deletions by name. Ask with AskUserQuestion to run it, adjust it, or stop. Approval covers the deletions.
8. Once approved, run the plan to the end without checking in, except for decisions only the user can make.

## 7. Run the waves

Enter at build: follow `### Dispatch` under `## Enter at build` of `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md`. A slice blocked on an unclear claim is your writing to fix: rewrite the behavior and dispatch it again.

## 8. Measure again and report

1. Rerun the mutation runs of step 4 for every module whose tests changed, saving `after-*.json` beside the before reports.
2. Compare killed mutants per module. Fewer kills after the change means a rewrite or deletion dropped a claim. Find the slice from the survivors' lines and `git diff`, then dispatch it again with the survivor in the behavior.
3. Follow `### Verify` under `## Enter at build` of the same recipe file. When they noticed slow tests, run `uv run pytest -q --durations=15` too.

Report in plain words:

- **Asked for**: the depth, what they noticed and the conventions choice, as answered.
- **Checks**: each check the recipe's verify ran, with its summary line, and any check kind the project lacks.
- **What you noticed**: each item from step 1, and what changed for it or why nothing did.
- **Score**: killed mutants per module, before and after.
- **Changed**: tables and clusters rewritten as properties, properties and machines added, tests deleted by name.
- **Instruction files**: the conventions that shaped the plan, and any conflict the user settled.
- **Open**: blocked slices and the question each still needs.
- **Source bugs**: inputs Hypothesis found that break the code, or none.
