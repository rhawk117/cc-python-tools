---
name: upgrade-tests
description: >-
  Fixes a Python test suite, whole or in part, in one conversation, without making it worse or
  heavier. It checks that the project is ready, sends parallel snake-eyes readers through every test
  file and source module to find brittle, weak, slow, flaky and copy-pasted tests, rules no test
  checks and untested state machines, measures what the suite catches by mutation testing, asks one
  round of questions about what it found, then has worker agents carry out one approved plan. Tests
  that pin a fixed bug are locked, and the run ends only when a before and after comparison is clean.
when_to_use: >-
  When asked to fix, upgrade, clean up, speed up or slim down tests; when tests break on every
  refactor, are flaky, check nothing or let a bug through; when moving tests to property-based
  testing or Hypothesis, adding state-machine tests, removing redundant tests or raising a mutation
  score; for one test file, a folder or the whole suite.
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

What the user asked for: $ARGUMENTS

You judge and plan; `suite-audit` finds, measures and compares; readers read; workers edit. These rules hold for the whole run:

- **No tools, no upgrade.** When `suite-audit` or `worker-plan` cannot install, cannot start or exits 2, give the user its message, say that nothing was changed, and stop. The one exception is a message that names a step of this skill to do first: do that step. Never go on by hand, even when the change looks small and the user approved the plan in advance: without the commands nothing checks that the suite kept what it caught, and that check is what the user asked for.
- **The suite never gets worse or heavier.** Every fault it caught before is still caught, no regression test changes, it has no more lines than the user approved, and it is not slower. `suite-audit compare` decides that, not you.
- **Every step has a gate.** `suite-audit` refuses a step whose earlier step is missing and says what is missing. Do that step. Never work around the refusal, and never edit its state files, apart from `plan.yaml` in step 6.
- **When you lose track, run `suite-audit status`.** It prints which steps are done and the next command. Run it first after a compaction, an interruption or a resumed session.
- **You edit no test and no source file.** Workers do, from a brief. Write is only for `.python-agent-tools/plan.yaml`.
- **Do not ask what the request already answers.** An answer or approval written in the request counts as given. Otherwise the user hears from you twice: the questions in step 5 and the approval in step 6.

The commands are on the Bash tool's PATH. Run them by name from the project's folder.

## 1. Check the ground

Run `suite-audit preflight`. It runs the whole suite, records its time and size, and locks every test that pins a fixed bug: by its marker, its name or docstring, or because a fix commit added it.

- **`not ready:`** stop here. Give the user the whole list, each item with the command or change that settles it. Change nothing, send no reader, and do not settle an item yourself unless the request already allows it.
- **A run is in progress**: run `suite-audit status` and continue it. Use `--fresh` only when the user wants to start over.
- **`ready:`** keep the locked tests it lists for the approval. No step may change or delete them.

Then run `worker-plan project` and keep any `missing: KIND` line for the report.

## 2. Scan

Run `suite-audit scan`, with paths when the request names some: both the source and the tests, such as `suite-audit scan src/shop/pricing.py tests/test_pricing.py`. Without paths it takes the whole project.

Read every instruction file the report lists, with the files they import, for what they say about tests: layout, markers, fixtures, mocking, coverage gates. A convention that rules out a kind of change, such as "never delete tests", sets those candidates aside in step 4.

When the repository has no `.property-tests.yaml`, also run `test-harness check` on the tests. When it objects to the suite's layout or its Hypothesis profiles, the project has its own way of doing these: note it for step 5.

## 3. Send the readers

Run `suite-audit triage`. It writes one question file per reader and lists the readers. Together they cover every test file and every source module in the scope, so send all of them:

1. Dispatch one `python-agent-tools:snake-eyes` per listed file, up to ten at a time in one message. The whole prompt is: `Answer the question in FILE`, with the absolute path as printed.
2. Record what each answer shows, as step 4 describes, then run `suite-audit answered N...` for those readers. An answer that covers only some of its files is not an answer: send that reader again.
3. Run `suite-audit triage` again until it lists none.

Do not read the files yourself instead, however few there are: a reader has to say something about every test, and skimming is how weak tests get missed. When there are more than thirty readers, tell the user the number and offer a narrower scope first.

## 4. Record, then measure

**Record.** Open the cited lines of anything you mean to keep, judge it with `references/judging-candidates.md`, and add it with `suite-audit add --path PATH --rule RULE --message TEXT --subject NAME...`, one `--subject` per name:

| Heading in the answer | Rule | Path | Subjects |
| --- | --- | --- | --- |
| Brittle | `brittle-test` | test file | the tests |
| Weak | `weak-test` | test file | the tests |
| Slow or flaky | `slow-test` | test file | the tests |
| Same rule | `example-cluster` | test file | the tests |
| Unchecked rule | `example-cluster` when tests of that function can be replaced, otherwise `property` | test file, or source file | the tests, or the functions |
| Round trip | `round-trip` | source file | the function, then the one that undoes it |
| State machine | `state-machine` | source file | the class, then each method that changes state |

Prefer replacing over adding: one property in place of four examples makes the suite both stronger and lighter. Use `suite-audit leave N... --reason TEXT` for a scan candidate a reader or an instruction file speaks against. `add` refuses a locked test or an unknown name and says which.

**Measure.** Run `suite-audit measure` in the background once every reader has answered. It plants faults in the modules behind the candidates, one pytest run per fault, and adds the tests that catch nothing of their own as `dead-weight`. It saves each module, so a run that stops continues where it was. Use `--all` when the request is about the whole suite or about redundant tests. When the user said a bug got through, also run `test-harness replay --grep '^fix' TESTS`: it takes past fixes out again and shows which ones the tests miss.

**Judge the results** in `suite-audit report`:

- **Faults no test catches**: for each, find the input that would tell the changed code from the original. That input belongs to a property. Add it, or note why no input can tell them apart.
- **`dead-weight`**: compare each test with the reader's "Only here" list. The planted faults change operators, numbers, booleans and return values, never the words or format of a string. A test that checks something only there stays: `leave` it with that reason.

## 5. Ask one round of questions

Ask with one AskUserQuestion call, about what you found and not in general. Every question names the tests or rules it is about and puts your recommendation first. Pick the ones whose answer changes the plan:

- **What to change.** The candidates by kind with their counts: everything, only what the user complained about, or a selection.
- **What is promised.** An unchecked rule or a surprising behavior: is it a promise a test should hold, or an accident? A test for an accident is the next brittle test.
- **What is odd on purpose.** Weak, slow or strange tests that look deliberate: keep or change?
- **What is public.** For brittle tests, which function the claim should be made about, when the code does not show it.
- **Whose conventions win.** `plugin-where-silent` (recommended): the project's instruction files decide wherever they speak, this plugin's rules elsewhere. `project`: only the project's. `plugin`: this plugin's. When two instruction files disagree, or step 2 found a different layout, put that in this question.

Set aside what the answers rule out with `suite-audit leave`, giving the answer as the reason.

## 6. Plan, and get one approval

1. `suite-audit plan --pick EXPR --conventions CHOICE`, where EXPR is `all`, numbers, ranges or rules. It writes `.python-agent-tools/plan.yaml` with one change to one file per slice. When it names modules that still need measuring, run `suite-audit measure` again.

2. Replace every `FILL IN` with the decision itself, as `references/tiny-slices.md` describes. This is the step the result depends on: a worker sees nothing but its brief.

3. When something is shared by several slices, such as a strategy or a fixture, add a `pip-squeak` slice for it that they wait on, and set `stages: [build, tests]`.

4. `worker-plan check` until it prints the waves. When it wants a `module`, set the source module that slice's tests call.

5. Estimate the change in lines: what goes, what comes. When the total grows, drop the least valuable additions, or ask for that number of lines.

6. Ask for the approval with one AskUserQuestion call. Show first:

   - what changes, by file, in a sentence each;
   - every test that is deleted, by name;
   - the locked tests that stay as they are;
   - the lines and seconds now, and the lines the plan may add, zero unless you ask for more;
   - that the work is committed on the current branch, by name, in small commits. This is the question the recipe's `### Commit` asks, so do not ask it again.

   Offer: run it, run it without the additions that grow the suite, or change something.

7. `suite-audit approve`, with `--lines N` for growth the user accepted.

## 7. Run the plan

Follow `### Dispatch` and `### Commit` under `## Enter at build` of `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md`. Run every wave to the end without checking in.

- A slice that comes back blocked asks a question your brief left open: answer it in `behavior` and send it again.
- Keep every slice from growing its file beyond what the plan allows.
- When Hypothesis finds an input that breaks the source code, that is a bug in the code, not in the test. Do not bend the property to fit and do not fix the source: take that slice out, and report the input.

## 8. Compare

Follow `### Verify` of the same recipe section, then run `suite-audit compare` in the background. It runs the suite, measures the changed modules again and checks the size, the time and every locked test. **The run is done only when it exits 0.** On exit 1, each line names what to fix:

| It says | Do |
| --- | --- |
| `no longer caught` | find the slice that touched those tests and send it back with that fault in its `behavior` |
| `regression test gone` or `edited` | send the slice back to restore the test exactly as `git show BASE:PATH` has it, with BASE the commit before the first batch |
| `heavier` | delete what a property now covers, or take out the least valuable addition |
| `slower` | `uv run pytest -q --durations=15`, then narrow the slow strategy or machine |
| `fails` | send the slice back with the failure |

Then compare again. When the same line is still there after two attempts, revert that slice's commit with `git revert`, compare once more, and report the slice as open. A smaller upgrade is a good result; a worse suite is not.

## 9. Report

In plain words, and only what applies:

- **Asked for**: each complaint in the request, and what changed for it or why nothing did.
- **Before and after**: the table `suite-audit compare` printed, and whether it was clean.
- **Changed**: tests rewritten, properties and machines added, tests deleted by name.
- **Locked**: how many regression tests stayed as they were.
- **Checks**: each check with its result, and any check kind the project lacks.
- **Left alone**: what was set aside, with the reason.
- **Open**: slices that are blocked or were reverted, and what each still needs.
- **Source bugs**: inputs that break the code, or none.
