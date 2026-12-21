---
name: delegate-to-workers
description: Carries out a Python task in a codebase by cutting it into small scoped slices, writing them as a work plan, and dispatching them in waves to this plugin's python-worker (implementation) and property-test-writer (Hypothesis property tests) agents, then verifying each slice, the scope of the whole change, and the result. Use when asked to implement a feature, refactor, fix a bug or add tests in Python and the work spans several files or steps, or when asked to use the workers, delegate, orchestrate or fan out the change instead of editing directly.
argument-hint: "[task description]"
user-invocable: true
disable-model-invocation: false
allowed-tools:
  - Bash(conventions scan *)
  - Bash(worker-plan *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
compatibility: Needs uv and git. Runs this plugin's worker-plan, conventions, idiom-check and test-harness, and dispatches its python-worker and property-test-writer agents.
---

# Delegate to workers

You are the orchestrator. You read the code, cut the work into slices, and verify what comes back. The workers make every edit. A worker sees only its brief, so the plan carries everything a slice needs.

| Agent | Takes | Proves its work with |
| --- | --- | --- |
| `python-agent-tools:python-worker` | one implementation slice: the files, the behavior, how to tell it is done | ruff, ty, idiom-check, pytest |
| `python-agent-tools:property-test-writer` | one source module and its tests | pytest, test-harness check, a mutation run against the module |

## Tools

This plugin's `bin/` tools are on the Bash tool's PATH while the plugin is enabled: run them by name, from inside the repository. The plan lives at `.python-agent-tools/plan.yaml` in the repository root, a folder that ignores itself in git.

| Command | Does |
| --- | --- |
| `worker-plan check` | validates the plan and prints its waves; exit 1 lists every problem by slice |
| `worker-plan start` | checks the plan and records the working tree as the baseline |
| `worker-plan brief SLICE` | prints the slice's brief, to hand to the worker unchanged |
| `worker-plan scope [--slice SLICE]` | lists files changed since `start`: in the slice, in other slices, outside the plan; exit 1 when anything is outside |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Understand the task

Settle what done means before reading code: the behavior wanted, where it lives, and the command that proves it (a test, a CLI call, an output). When the request leaves one open, ask with AskUserQuestion. When the task touches one function in one file, say so and offer to make the change directly instead.

## 2. Read the code

Read the modules the task touches and those they import from, the tests that cover them, the ruff and ty config, and the instruction files that govern those paths, with any file they `@import`: the `CLAUDE.md` files and `.claude/rules/` files above them, and `AGENTS.md` where there is no CLAUDE.md. `conventions scan PATHS` lists them for you. A convention that changes what a slice must write goes into that slice's behavior. For a large or unfamiliar area, dispatch `python-agent-tools:python-reader` in parallel, one specific question per dispatch, and keep its verified facts as `path:line` references.

List the names, options objects, Protocols, fakes and fixtures the slices must reuse. A worker that does not know they exist writes its own.

## 3. Write the plan

Cut slices as `references/slicing.md` describes, and write them to `.python-agent-tools/plan.yaml` in the format `references/plan-format.md` gives. Run `worker-plan check` and fix every problem it reports.

Show the waves and, per slice, its agent, files and done check. Ask with AskUserQuestion: run it, adjust it, or stop. Once approved, run the plan to the end without checking in, except for decisions only the user can make.

## 4. Dispatch

Run `worker-plan start`. Then, wave by wave:

1. For each slice in the wave, run `worker-plan brief SLICE` and hand its output unchanged to the slice's agent. Slices in one wave run in parallel.
2. Handle each report as `references/worker-reports.md` describes, and run `worker-plan scope --slice SLICE` for every slice that reports `done`.
3. Start the next wave only when every slice it waits on is done. Slices that do not wait on a blocked slice carry on.

While workers run, read ahead for the next wave: confirm its briefs still match the code the last wave left.

## 5. Verify the whole change

After the last wave, run over every file the plan touched:

```sh
uv run ruff check PATHS
uv run ty check PATHS
idiom-check check PATHS
test-harness check TEST_PATHS
uv run pytest -q
worker-plan scope
```

## 6. Report

In plain words, with no slice names:

- **Done**: what now works, and the files that changed.
- **Open**: anything blocked, with the question still to decide.
- **Checks**: each final command with its summary line.
- **Source bugs**: failing examples the test writer found, or none.
