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

Call `python-agent-tools:review-python` with three things, so that it asks for none of them again: the scope, which is the files the plan changed or, when build did not run, the files or folder the request names; the conventions choice; and the contract path, or `none` when there is no contract. It writes the report under `.python-agent-tools/reviews/` and, for the findings the user picks, a new plan. The picked findings go through build once more, then `conventions verify`, which marks the checker findings that are gone as fixed. Review findings have no checker: dispatch a reader per file, "Does this still hold at these lines?", confirm its answer at the line, and mark the fixed ones with `conventions close N...`. The review is not repeated by itself.

## Enter at build

For any skill that brings its own plan, such as `python-agent-tools:enforce-conventions`, `python-agent-tools:upgrade-tests` and `python-agent-tools:review-python`. Before the dispatch, the plan must hold:

- `goal`, one sentence;
- `conventions`, the choice asked in this run;
- `check_commands`, as `worker-plan project` printed them. When its `project folder:` line names a folder other than the repository root, write each one as `cd 'FOLDER' && COMMAND`, because workers start at the repository root;
- `stages`, and slices for each stage that dispatches;
- a passing `worker-plan check`, and the user's approval of the plan.

Three more keys are optional, and are chosen before the dispatch:

- `setup_commands`: what a fresh checkout needs before the checks can run, such as `uv sync --all-packages`. Each worker runs them once in its worktree. Leave the key out when the first `uv run` installs everything.
- `repository_tests`: the test commands that cover the repository as a whole, such as a check of a manifest or of the documents. Every worker runs them, because the tests beside the files it changed do not show that break.
- `behavior_commands`: commands whose output the plan must not change, such as `TOOL --help` or a report over a fixed input. Set it for a refactor, a package move or a convention fix. `worker-plan start` runs each command twice, so it must change no file and print the same text each time.

The steps below are written for any plan and for either writing agent, `pip-squeak` or `hypothetically`.

### Worktrees

Both writing agents set `isolation: worktree`: each one works in a git worktree of its own under `.claude/worktrees/`, so parallel workers never see each other's half-finished edits. That worktree is a checkout of a commit, which has three consequences. Settle them before the first dispatch:

- **Commit first.** A worker does not get uncommitted changes. When `git status` lists changes that a slice builds on, ask the user whether to commit them.
- **Ignore the folder.** When `git check-ignore .claude/worktrees/x` prints nothing, ask the user to let you add `/.claude/worktrees/` to `.gitignore`. Otherwise the checks and `worker-plan scope` read the worktrees as part of the project.
- **Name the base.** Claude Code starts a worktree from the remote's default branch unless the user's settings hold `worktree.baseRef: "head"`. The `Base commit:` line of the brief makes the worker move to your commit, and a worker that cannot move there reports that instead of editing.

When a dispatch fails because the session cannot create worktrees, do not retry it and do not make the edits yourself. Send the same brief to a `general-purpose` agent that works in your checkout. Tell it to load the writing agent's skill first (`python-agent-tools:tasteful-python` for `pip-squeak`, `python-agent-tools:property-based-testing` for `hypothetically`), to edit only the files the brief names and to leave them uncommitted. Agents that run at the same time must not share a file. The change is then already in your checkout: skip step 4 below and the worktree removal in step 6, and name this in the report.

### Dispatch

Run `worker-plan start` once for the whole plan. It records the files, the definitions of the Python code and the output of the behavior commands, and the later checks compare with that record, through every commit. Do not run it again during the plan: that drops the comparison with the state before the work.

Then hand the slices out in batches:

1. **Group the slices.** One worker takes two or three slices, more only when each is a few lines, because its turn limit covers them all. Put slices together that wait on each other, share files or need the same modules read. Run two or three workers at a time, never one per slice. A batch can go out when everything its slices wait on is committed or sits in the same batch.

2. **Brief.** Run `worker-plan brief SLICE...` with the batch's slices and hand the output unchanged to one new worker of the slices' agent.

3. **Read the reports** as `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/worker-reports.md` describes, in the worktree the agent's result names. What is wrong goes back to the same worker, which still has the worktree and the context.

4. **Bring the change back** once the batch is right. From the repository root, with `TREE` for the worktree:

   ```sh
   git -C TREE add --intent-to-add -- NEW_FILES
   git -C TREE diff --binary HEAD > "$TMPDIR/batch.patch"
   git apply "$TMPDIR/batch.patch"
   ```

   Do this once per worktree. When `git apply` refuses, two batches changed the same file: order their slices with `after` and give the later one to a new worker.

5. **Check the result.** Run `worker-plan scope --slice SLICE` for each slice of the batch, and the plan's check commands over its files. When the plan has `behavior_commands`, run `worker-plan behavior`: a difference goes back to the slice that caused it. When the batch only moves or renames files, run `worker-plan definitions` as well: anything under Changed, Gone or New needs a reason from the plan.

6. **Commit the batch**, as `### Commit` below describes, then remove its worktree with `git worktree remove --force --force TREE` and delete its branch. The second `--force` is for the lock Claude Code sets. In a sandboxed session both commands need to run outside the sandbox.

7. **Check what comes next.** For each waiting slice whose files or `reuse` names this batch touched, check that the names, signatures and behaviors in its brief still hold in the current code. Open the files yourself when they are few; otherwise dispatch one reader per slice with the list from the brief. Correct the plan where they do not, and rerun `worker-plan check`.

Slices that do not wait on a blocked slice carry on.

### Commit

You commit; the workers do not. Commit each batch as soon as it is brought back and passes its checks, so that no run leaves one large uncommitted change. Workers that still run are not disturbed: a commit does not reach their worktrees.

1. Follow the repository's instruction files on commits and branches. When they are silent, copy the style of `git log`. When they forbid committing, or the current branch is the default one, ask the user once before the first commit.
2. Run `worker-plan scope` first, then stage the batch's files by name, never with `git add -A`. Leave out changes the plan did not make.
3. When the repository configures git hooks that are not installed, run the hook tool on the staged files before committing. Fix what a hook reports; never pass `--no-verify`.

When the user or the repository forbids commits, give all remaining slices that build on uncommitted work to the worker that did it, because no new worktree would have it.

Do not push unless the user asks.

### Verify

After the last batch is committed, run the plan's `check_commands`: the formatter, linter and type checker commands over the files the plan touched, and the test command without paths, so the whole suite runs. Run each of the plan's `repository_tests`. Then run `worker-plan scope`, and `worker-plan behavior` when the plan has `behavior_commands`. Run `idiom-check check PATHS` and `test-harness check TEST_PATHS` only when `conventions` is `plugin` or `plugin-where-silent`. A check kind the project lacks is named in the report and does not fail the run.

While those run, make these checks, yourself when the plan touched a few files and with readers in parallel when it touched many:

- one per slice: "For each of these statements, which line implements it and which test asserts it?", with the slice's `behavior` split into statements. A statement with no line, or no test, is a gap.
- one per name whose signature or meaning changed: "Does any caller, document or config file still use the old form?"

Confirm each gap by opening the code, then send it back to an agent of the same type, several gaps to one worker.
