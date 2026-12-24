---
name: workflow
description: >-
  Takes any Python task you describe and runs this plugin's workflow on it from start to finish. You
  pick the depth: Light (build and checks), Standard (a sliced plan and property tests) or Heavy (an
  approved contract first and a maintainability review last). A task that is not a code change goes
  to the plugin skill that fits it. Ends with a report that accounts for every stage.
argument-hint: "[task description]"
user-invocable: true
disable-model-invocation: true
allowed-tools:
  - Bash(conventions *)
  - Bash(worker-plan *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
  - Write
compatibility: >-
  Needs uv and git. Runs this plugin's worker-plan, conventions, idiom-check and test-harness, calls
  its implementation-loop, automate-task, upgrade-tests, enforce-conventions, review-python and
  design-contract skills, and dispatches its agents.
---

# Workflow

The task: $ARGUMENTS

When no task is given above, ask for one in plain text and stop.

You choose the route, ask once, and see the run through to its report. The user started this skill so that they need not know which of the plugin's skills fits, and so that no stage goes missing. These rules hold for the whole run:

- **You do not edit project code**, except at Light when the user chose you as the editor. Workers make every other edit. Write is pre-approved for files under `.python-agent-tools/` only.
- **The run ends at the report in step 4.** A finished batch, a passing test or a skill you called returning is not the end. Go on to the next stage in the same turn, unless a worker is still running or a question below is open.
- **Stop for the user only** at the opening dialog, at the approvals the depth names, and for a decision only they can make: changed scope, a public interface nobody agreed to, a new dependency, a tool config change, or a commit the repository's rules do not settle.
- **Do not ask what the request already answers.** An answer or approval written in the task counts as given. An answer in a `plan.yaml` from an earlier run does not.

## 1. Choose the route

Decide from the task, before any dialog:

| The task | Route |
| --- | --- |
| changes a project's Python: a feature, a fix, a refactor, tests for one change | step 2 |
| a script for a chore the user does by hand or on a schedule | `python-agent-tools:automate-task` |
| improves a test suite as a whole: slow, flaky, brittle, redundant, misses bugs | `python-agent-tools:upgrade-tests` |
| brings existing code in line with conventions or checker findings | `python-agent-tools:enforce-conventions` |
| judges code, with fixes only for what the user picks | `python-agent-tools:review-python` |
| settles an interface without building it | `python-agent-tools:design-contract` |
| moves the project to a newer Python version | `/python-agent-tools:upgrade-python VERSION`, which only the user can start |

For the last row, give the user that command with their version filled in, and stop: you cannot call that skill. For every other row but the first, say in one line which skill you picked and why, then call it with the task as the user wrote it. It asks its own opening questions, so ask none here. A depth the user named goes along; `upgrade-tests` has none, so there it only narrows the scope: Light means the files they named. Follow that skill to the end of its own report, then do step 4 with its stages in place of the depth's.

When the task holds two of these, say the order you will run them in, and finish one before you open the next. When two rows fit equally well, ask which one with AskUserQuestion.

## 2. Look, then ask once

Run `worker-plan project`. When it exits non-zero, show its message unchanged and stop. Otherwise keep the check commands, the `project folder:` line and any `missing: KIND` line.

Search for the names in the task and open what they lead to, just far enough to know which modules change and who calls them. Then make one AskUserQuestion call that holds:

- **Depth**, the one you recommend first, with the reason taken from what you found:

  | Option | Stages | Recommend it when |
  | --- | --- | --- |
  | Light, you edit | build | one module changes and the behavior wanted is clear |
  | Light, a worker edits | build | the same, and the user wants their checkout left alone while it is written |
  | Standard | build, tests | several modules change, or callers will see different behavior |
  | Heavy | contract, build, tests, review | there is a new public interface, rules with several outcomes, or a mistake would lose money or data |

- **Conventions**, recommended first:

  - `plugin-where-silent` (recommended): the project's instruction files decide wherever they speak, and this plugin's rules decide where they are silent;
  - `project`: only the project's instruction files decide; this plugin's rules are not applied;
  - `plugin`: this plugin's rules decide.

- **Done**: up to two questions the task leaves open about the behavior wanted.

When a stage would have nothing to do, say so in that option's text: a refactor that changes no behavior gives the tests stage no new claim, and a change behind an unchanged interface gives the contract stage nothing to agree. Leave that stage out and give the reason in the report.

## 3. Run the depth

### Light

The opening answer is the approval, so there is no plan to show. When the work turns out to need more than one module's source or a change to a public interface, stop and ask whether to move up to Standard.

**You edit:**

1. Load `python-agent-tools:tasteful-python` and `python-agent-tools:property-based-testing` with the Skill tool. Under `project` conventions their design rules guide you and their house style does not apply.
2. Write the test first and run it on the unchanged code. For a fix it must fail for the reported reason; if it passes, the cause is somewhere else, so find it before you edit. For a refactor, the tests that cover the code must pass before you start.
3. Make the change.
4. Run every check command from step 2, with the tests in full. The listed formatter command only checks, so run the same tool in its writing form on your files first. Unless the choice is `project`, also run `idiom-check check PATHS` and `test-harness check TEST_PATHS`. Fix what they report without suppressing it.
5. Leave the change uncommitted and say so in the report.

**A worker edits:** read the code yourself, then write `.python-agent-tools/plan.yaml` in the format of `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/plan-format.md`, with `stages: [build]` and one `pip-squeak` slice, or two when the change has two behaviors. Its `files` include the test file and its `behavior` names the test to add. Run `worker-plan check` until it passes, then follow `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md` from `## Enter at build` through `### Verify`.

### Standard and Heavy

Call `python-agent-tools:implementation-loop` with the task, the conventions choice, the depth's stages and what done means. It takes these as answered, and does the reading, the plan, the waves and the checks. The user approves the plan at both depths. At Heavy they also approve the contract before any code is written, and pick the review findings to fix.

## 4. Account for every stage, then report

Before you write the report, find the evidence for each stage of the depth:

| Stage | Evidence |
| --- | --- |
| contract | the contract file, with status `ready` |
| build | every slice's change is in the checkout and `worker-plan scope` lists nothing outside the plan; at Light with you editing, the diff |
| tests | the test files, and the result of each mutation run |
| review | the report under `.python-agent-tools/reviews/`, passed by `check_citations`, and the picked findings fixed |
| checks, at every depth | output from this run, after the last edit, for each check command |

A stage without evidence has not run. Run it now. When it cannot run, it goes under **Not run** with the reason, never left out.

Report in plain words, without slice names:

- **Done**: what works now, and the files that changed.
- **Checks**: each command with its result, and any check kind the project lacks. For a fix, whether the new test failed on the old code.
- **Tests** and **Review**: the mutation result, and the review's path with what was fixed, when the depth has them.
- **Not run**: each stage or check that did not run, with the reason, or none.
- **Open**: blocked work, the question it waits on, and bugs found outside the task.
- **State**: committed, with the subjects, or uncommitted.
