# Implement recipe

The stages of an implementation-loop run, and the steps other skills enter at. Each row names what the stage runs, the file it reads and the file it writes. A stage the user did not choose is skipped, and the stage after it reads what the table names in its place.

| Stage | Runs | Reads | Writes |
| --- | --- | --- | --- |
| contract | `python-agent-tools:design-contract` | the request | `.python-agent-tools/contracts/<name>.md` |
| build | `python-agent-tools:pip-squeak` slices | the contract file and `.python-agent-tools/plan.yaml` | the code the plan's slices name |
| tests | `python-agent-tools:hypothetically` slices, in waves after the code they cover | the contract file and the code build wrote | the test files the slices name |
| review | `python-agent-tools:review-python` | the contract file and the files the plan changed | `.python-agent-tools/reviews/<scope-slug>.md`, and for picked findings a new `.python-agent-tools/plan.yaml` that build reads |

Without a contract, build and tests read the request's behavior as the plan's `behavior` lines state it. Without build, tests and review read the code as it is.

## Contract

Run `python-agent-tools:design-contract` with the request. It asks its own questions and writes one contract file, with status `ready` or `blocked`.

- `ready`: the plan's `contract_file` is that path, and each slice's `behavior` follows the declarations in the file.
- `blocked`: stop before build. Ask the user the choices the file lists, through AskUserQuestion. Build does not start until the contract is ready.

## Build

Build runs the plan's `pip-squeak` slices. It reads the contract file, when there is one, and the plan, and writes the code the slices name. Dispatch and verify follow under `## Enter at build`.

## Tests

Tests runs the plan's `hypothetically` slices, in waves after the code they cover. It reads the contract file and the code build wrote, and writes the test files its slices name. The agent preloads `python-agent-tools:property-based-testing`. Dispatch and verify follow under `## Enter at build`.

## Review

Call `python-agent-tools:review-python` with three things, so that it asks for none of them again: the scope, which is the files the plan changed or, when build did not run, the files or folder the request names; the conventions choice; and the contract path, or `none` when there is no contract. It writes the report under `.python-agent-tools/reviews/` and, for the findings the user picks, a new plan. The picked findings go through build once more, then `conventions verify`. The review is not repeated by itself.

## Enter at build

For any skill that brings its own plan, such as `python-agent-tools:enforce-conventions`, `python-agent-tools:upgrade-tests` and `python-agent-tools:review-python`. Before the dispatch, the plan must hold:

- `goal`, one sentence;
- `conventions`, the choice asked in this run;
- `check_commands`, as `worker-plan project` printed them. When its `project folder:` line names a folder other than the repository root, write each one as `cd 'FOLDER' && COMMAND`, because workers start at the repository root;
- `stages`, and slices for each stage that dispatches;
- a passing `worker-plan check`, and the user's approval of the plan.

Two more keys are optional, and are chosen before the dispatch. `repository_tests` holds the test commands that cover the repository as a whole, such as a check of a manifest or of the documents: every worker runs them, because the tests beside the files it changed do not show that break. `behavior_commands` holds commands whose output the plan must not change, such as `TOOL --help` or a report over a fixed input. Set it for a refactor, a package move or a convention fix. `worker-plan start` runs each command twice, so it must change no file and print the same text each time.

The steps below are written for any plan and for either writing agent, `pip-squeak` or `hypothetically`.

### Dispatch

Run `worker-plan start` once for the whole plan. It records the files, the definitions of the Python code and the output of the behavior commands, and the later checks compare with that record, through every commit. Do not run it again during the plan: that drops the comparison with the state before the work. Then, wave by wave:

1. For each slice in the wave, run `worker-plan brief SLICE` and hand its output unchanged to the slice's agent. Slices in one wave run in parallel.
2. Handle each report as `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/worker-reports.md` describes, and run `worker-plan scope --slice SLICE` for every slice that reports `done`.
3. Once the wave is in, dispatch one reader per slice of the next wave whose files or `reuse` names the last wave touched: "Do these names, signatures and behaviors still hold in the current code?", with the list from the brief. Do not check this yourself in place of the reader. Correct the plan where they do not, and rerun `worker-plan check`.
4. When the plan has `behavior_commands`, run `worker-plan behavior`. A difference goes back to the slice that caused it. When the wave only moves or renames files, run `worker-plan definitions` as well: anything under Changed, Gone or New needs a reason from the plan.
5. Commit the wave, as `### Commit` below describes.
6. Start the next wave only when every slice it waits on is done. Slices that do not wait on a blocked slice carry on.

### Commit

You commit; the workers do not. Commit each wave as soon as its slices report `done` and pass their checks, so that no run leaves one large uncommitted change. Commit the last wave after `### Verify` passes.

1. Commit only while no worker is running, because a git hook that stashes or fixes files would change them under the worker.
2. Follow the repository's instruction files on commits and branches. When they are silent, copy the style of `git log`. When they forbid committing, or the current branch is the default one, ask the user once before the first commit.
3. Run `worker-plan scope` first, then stage the wave's files by name, never with `git add -A`. Leave out changes the plan did not make.
4. When the repository configures git hooks that are not installed, run the hook tool on the staged files before committing. Fix what a hook reports; never pass `--no-verify`.

Do not push unless the user asks.

### Verify

After the last wave, run the plan's `check_commands`: the formatter, linter and type checker commands over the files the plan touched, and the test command without paths, so the whole suite runs. Run each of the plan's `repository_tests`. Then run `worker-plan scope`, and `worker-plan behavior` when the plan has `behavior_commands`. Run `idiom-check check PATHS` and `test-harness check TEST_PATHS` only when `conventions` is `plugin` or `plugin-where-silent`. A check kind the project lacks is named in the report and does not fail the run.

While those run, dispatch readers in parallel. They make these checks, not you:

- one per slice: "For each of these statements, which line implements it and which test asserts it?", with the slice's `behavior` split into statements. A statement with no line, or no test, is a gap.
- one per name whose signature or meaning changed: "Does any caller, document or config file still use the old form?"

Confirm each gap by opening the code, then send it back to the slice's agent.
