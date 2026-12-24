---
name: implementation-loop
description: >-
  Implements a Python change that spans several files, run as a recipe of stages (a contract for the
  public interface, build code in slices, property tests and a maintainability review). Asks once
  which conventions to follow and which stages to run, fans the reading out to parallel snake-eyes
  agents, writes a work plan, dispatches pip-squeak and hypothetically agents in waves and verifies
  the plan's check commands. Use when asked to implement a feature, refactor, fix a bug or add tests
  in Python and the work spans several files or steps, or when asked to delegate, orchestrate or fan
  out a change instead of editing directly.
argument-hint: "[task description]"
user-invocable: false
disable-model-invocation: false
allowed-tools:
  - Bash(conventions *)
  - Bash(worker-plan *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
  - Write
compatibility: >-
  Needs uv and git. Runs this plugin's worker-plan, conventions, idiom-check and test-harness, calls
  the python-agent-tools:design-contract and python-agent-tools:review-python skills (the review
  dispatches guido-says), and dispatches its snake-eyes, pip-squeak and hypothetically agents.
---

# Implementation loop

You are the orchestrator. Readers gather the facts, you decide and write the plan, workers make every edit. A worker sees only its brief, so the plan carries everything a slice needs. `references/recipe.md` holds each stage: what it runs, the file it reads, the file it writes, and the dispatch and verify steps.

This skill edits no project code itself: Write is for files under `.python-agent-tools/` only, and the skill sets no `disallowed-tools`, so this rule is stated here and holds for you.

| Agent | Takes | Returns |
| --- | --- | --- |
| `python-agent-tools:snake-eyes` | one question about the code | facts with `path:line`; edits nothing |
| `python-agent-tools:pip-squeak` | two or three implementation slices, each with its files, the behavior and how to tell it is done | the change, uncommitted in a worktree of its own, proved with the plan's check commands, and idiom-check when the plugin's rules apply |
| `python-agent-tools:hypothetically` | two or three test slices, each with one source module and its tests | the tests, uncommitted in a worktree of its own, proved with the plan's check commands and, when the plugin's rules apply, test-harness check and a mutation run against the module |

When another skill hands over a plan, start at `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md` under `## Enter at build` and ask nothing the plan already holds.

## Tools

This plugin's `bin/` tools are on the Bash tool's PATH while the plugin is enabled: run them by name, from inside the repository. The plan lives at `.python-agent-tools/plan.yaml` in the repository root, a folder that ignores itself in git.

| Command | Does |
| --- | --- |
| `worker-plan project` | prints the project's tools and check commands; exit 2 when the project is not uv |
| `worker-plan check` | validates the plan and prints its waves; exit 1 lists every problem by slice |
| `worker-plan start [--timeout SECONDS]` | checks the plan and records the baseline: the working tree, the definitions of the Python code and the output of the plan's `behavior_commands` |
| `worker-plan brief SLICE...` | prints the briefs of one worker's slices, with the base commit and the setup commands, to hand to the worker unchanged |
| `worker-plan scope [--slice SLICE]` | lists files changed since `start`, committed or not: in the slice, in other slices, outside the plan; exit 1 when anything is outside |
| `worker-plan behavior [--timeout SECONDS]` | runs the `behavior_commands` again and prints a diff for each whose output changed; exit 1 when one did |
| `worker-plan definitions` | lists the functions, classes and other top-level code that moved, changed, went or appeared since `start`; exit 1 when anything did more than move |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Check the project and ask once

Run `worker-plan project` first. On exit 2, show its one line unchanged and stop. On success, keep the check commands it prints and any `missing: KIND` line for the plan and the report.

When `python-agent-tools:workflow` started this run, its opening dialog already settled the conventions, the stages and what done means. Take them from it and go to section 2 without asking again.

Otherwise, settle what done means before reading code: the behavior wanted, where it lives, and the command that proves it. Then ask once, with one AskUserQuestion call that holds:

- **Conventions**, recommended first, one line each:

  - `plugin-where-silent` (recommended): the project's instruction files decide wherever they speak, and this plugin's rules decide where they are silent;
  - `project`: only the project's own instruction files decide; this plugin's rules are not applied;
  - `plugin`: this plugin's rules decide.

  The project's ruff and type checker settings hold in all three. The answer goes into this run's plan only; the next run asks again.

- **Stages** (multiSelect): the proposed stages, each marked, with one line on why it fits or is left out:

  - `contract` when the change adds or changes a public interface, or has rules with several outcomes;
  - `build` always, unless the request only asks for a contract, tests or a review;
  - `tests` when behavior changes;
  - `review` when the change spans several modules or the user asks for it.

- **Done**: any question the request leaves open about what done means.

When the task touches one function in one file, say so in the same call and offer to make the change directly instead.

## 2. Run the contract stage

When `contract` was chosen, run it as `references/recipe.md` describes. A blocked contract stops the run before build.

## 3. Fan out the reading

Sections 3 and 4 run only when `build` or `tests` was chosen.

Search for the names in the request to find the paths involved. `references/reader-questions.md` says when a reader pays and when you read the code yourself. For the questions that call for readers, dispatch `python-agent-tools:snake-eyes` in parallel, one question per dispatch, written as that file describes. Cover each row the task touches:

| Ask | The plan uses it for |
| --- | --- |
| How does this behavior work today, from entry point to side effect? One reader per entry point. | `behavior`, and where to cut |
| Who calls, imports or implements each name that will change, and what do they rely on? One reader per name. | `files`, and slices for the callers |
| Which tests cover each module, what do they assert, and which fakes, fixtures and strategies do they use? One reader per module. | `tests`, `reuse`, `done_when` |
| Which existing options objects, Protocols, value types and helpers already do part of this? One reader per package. | `reuse`: a worker that does not know they exist writes its own |
| Where does the repository already do something of the same shape, and how is it laid out? | the pattern the slices follow |

While they run, run `conventions scan PATHS --conventions CHOICE` and read the instruction files it lists yourself, with any file they `@import`, and the ruff and ty config. A convention that changes what a slice must write goes into that slice's behavior. The scan merges into the recorded findings and keeps their verdicts. When a findings record exists under another conventions choice, `scan` exits 2 and names the recorded one. `--fresh` starts over and drops every recorded judgment, so ask the user before you use it.

Send a second round for what the first left open. Then open the cited lines the plan will rest on.

## 4. Write the plan

Cut slices as `references/slicing.md` describes, and write them to `.python-agent-tools/plan.yaml` in the format `references/plan-format.md` gives. Record the conventions answer, the stages chosen, the check commands from `worker-plan project` as `check_commands`, `contract_file` when the contract stage ran, and `repository_tests` and `behavior_commands` when the change calls for them, as `references/recipe.md` describes. When the `project folder:` line of `worker-plan project` names a folder other than the repository root, write each check command as `cd 'FOLDER' && COMMAND`, because workers start at the repository root. Run `worker-plan check` and fix every problem it reports.

Show the waves and, per slice, its agent, files and done check. Ask with AskUserQuestion: run it, adjust it, or stop. This dialog covers the plan only and does not ask about conventions or stages again. Once approved, run the plan to the end without checking in, except for decisions only the user can make.

## 5. Run the stages

After approval, run the build and tests stages as `references/recipe.md` describes under `## Enter at build`: the dispatch and verify steps are the same for every plan. Then run the review stage when it was chosen. Its picked findings come back as a plan that goes through build once more.

## 6. Report

In plain words, with no slice names:

- **Done**: what now works, and the files that changed.
- **Open**: anything blocked, with the question still to decide.
- **Checks**: each command in the plan's `check_commands` with its summary line, the repository tests and `worker-plan behavior` when the plan has them, and any check kind the project lacks, named here.
- **Review**: the report's path, when the review stage ran.
- **Source bugs**: failing examples the test writer found, or none.
