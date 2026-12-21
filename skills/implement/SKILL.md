---
name: implement
description: Implements a Python change that spans several files. Fans the reading out to parallel python-reader agents, cuts the change into small slices in a work plan, dispatches them in waves to python-worker (code) and property-test-writer (Hypothesis tests) agents, and verifies each slice and the whole result. Use when asked to implement a feature, refactor, fix a bug or add tests in Python and the work spans several files or steps, or when asked to delegate, orchestrate or fan out a change instead of editing directly.
argument-hint: "[task description]"
user-invocable: true
disable-model-invocation: false
allowed-tools:
  - Bash(conventions scan *)
  - Bash(worker-plan *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
compatibility: Needs uv and git. Runs this plugin's worker-plan, conventions, idiom-check and test-harness, and dispatches its python-reader, python-worker and property-test-writer agents.
---

# Implement

You are the orchestrator. Readers gather the facts, you decide and write the plan, workers make every edit. A worker sees only its brief, so the plan carries everything a slice needs.

| Agent | Takes | Returns |
| --- | --- | --- |
| `python-agent-tools:python-reader` | one question about the code | facts with `path:line`; edits nothing |
| `python-agent-tools:python-worker` | one implementation slice: the files, the behavior, how to tell it is done | the change, proved with ruff, ty, idiom-check and pytest |
| `python-agent-tools:property-test-writer` | one source module and its tests | the tests, proved with pytest, test-harness check and a mutation run against the module |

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

## 2. Fan out the reading

Search for the names in the request to find the paths involved. Then dispatch `python-agent-tools:python-reader` in parallel, one question per dispatch, written as `references/reader-questions.md` describes. Cover each row the task touches:

| Ask | The plan uses it for |
| --- | --- |
| How does this behavior work today, from entry point to side effect? One reader per entry point. | `behavior`, and where to cut |
| Who calls, imports or implements each name that will change, and what do they rely on? One reader per name. | `files`, and slices for the callers |
| Which tests cover each module, what do they assert, and which fakes, fixtures and strategies do they use? One reader per module. | `tests`, `reuse`, `done_when` |
| Which existing options objects, Protocols, value types and helpers already do part of this? One reader per package. | `reuse`: a worker that does not know they exist writes its own |
| Where does the repository already do something of the same shape, and how is it laid out? | the pattern the slices follow |

While they run, run `conventions scan PATHS` and read the instruction files it lists yourself, with any file they `@import`, and the ruff and ty config. A convention that changes what a slice must write goes into that slice's behavior.

Send a second round for what the first left open. Then open the cited lines the plan will rest on.

## 3. Write the plan

Cut slices as `references/slicing.md` describes, and write them to `.python-agent-tools/plan.yaml` in the format `references/plan-format.md` gives. Run `worker-plan check` and fix every problem it reports.

Show the waves and, per slice, its agent, files and done check. Ask with AskUserQuestion: run it, adjust it, or stop. Once approved, run the plan to the end without checking in, except for decisions only the user can make.

## 4. Dispatch

Run `worker-plan start`. Then, wave by wave:

1. For each slice in the wave, run `worker-plan brief SLICE` and hand its output unchanged to the slice's agent. Slices in one wave run in parallel.
2. Handle each report as `references/worker-reports.md` describes, and run `worker-plan scope --slice SLICE` for every slice that reports `done`.
3. Once the wave is in, dispatch one reader per slice of the next wave whose files or `reuse` names the last wave touched: "Do these names, signatures and behaviors still hold in the current code?", with the list from the brief. Correct the plan where they do not, and rerun `worker-plan check`.
4. Start the next wave only when every slice it waits on is done. Slices that do not wait on a blocked slice carry on.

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

While those run, dispatch readers in parallel:

- one per slice: "For each of these statements, which line implements it and which test asserts it?", with the slice's `behavior` split into statements. A statement with no line, or no test, is a gap.
- one per name whose signature or meaning changed: "Does any caller, document or config file still use the old form?"

Confirm each gap by opening the code, then send it back to the slice's agent.

## 6. Report

In plain words, with no slice names:

- **Done**: what now works, and the files that changed.
- **Open**: anything blocked, with the question still to decide.
- **Checks**: each final command with its summary line.
- **Source bugs**: failing examples the test writer found, or none.
