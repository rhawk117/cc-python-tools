# Handling worker reports

Every worker ends with a fixed report. `pip-squeak` returns `## Status` (`done` or `blocked`), `## Changes`, `## Checks` and `## Blocked on`. `hypothetically` returns `## Tests`, `## Checks`, `## Survivors`, `## Source bugs` and `## Questions`. `snake-eyes` edits nothing; `reader-questions.md`, beside this file, says how to use its `<report>`. A worker with several briefs returns the sections once per brief: handle each on its own. Its changes are uncommitted in its worktree, which the agent's result names, and `TREE` stands for that folder here. Trust the commands, not the summary: a worker that reports from memory of an earlier run is the most common way broken code is reported done.

## Done

1. `git -C TREE rev-parse HEAD` is the base commit of the brief, and `git -C TREE status --short` lists only files of the worker's slices. A file outside them means the worker strayed: read its diff, then add the file to the slice or have the worker revert it.
2. Rerun every command under `## Checks` in the worktree, with the paths shown there.
3. Read `git -C TREE diff -- FILES` against the slice's `behavior`. Read what the worker says it decided where the brief left room, and check it against the contract. When the change does something else, send the worker what is wrong, and add it to the slice's `behavior`.

Then bring the change back as step 4 of `### Dispatch` in `recipe.md` describes.

## Partial

A report marked partial means the worker hit its turn limit. Read `git -C TREE diff`, then resume the worker, or bring back the finished briefs and give the rest to a new worker. Put fewer slices in the next batch.

## Blocked

`pip-squeak` lists what is missing or in conflict under `## Blocked on`, with the options it sees. `hypothetically` does the same under `## Questions`. A one-change test slice blocked on its claim is the brief's fault: answer the open choice in `behavior` and dispatch again.

| The question is about | Do |
| --- | --- |
| a fact in the repository (a name, a path, an existing helper) | send a `snake-eyes` for it, add the answer to the slice's `reuse` or `behavior`, dispatch again |
| a choice between behaviors, a dependency, tool config, a public signature | ask the user with AskUserQuestion, giving the worker's options as written; write the answer into the slice and dispatch again |
| a lint or type suppression the worker thinks is right | look for a change that needs none first. When there is none, tell the worker to make the edit with its reason in the comment: the plugin's suppression hook asks the user. When that hook is not active, ask the user yourself |
| an edit the user refused | the user's words, quoted in the report, are the decision: write them into the slice and dispatch again. Never have the refused edit made another way |
| a rule conflict (the brief against tasteful-python, the skill against the repository's config) | ask the user which wins; the worker cannot decide this |

A slice blocked twice on the same question stops. Slices that do not wait on it carry on, and the final report lists it as open.

"Dispatch again" means the same worker while it can be resumed: it has the worktree and the context. A new worker starts from the last commit, without the unfinished work.

## Other things that go wrong

| Sign | What happened | Do |
| --- | --- | --- |
| a check under `## Checks` fails when you rerun it | the worker reported an earlier run | dispatch again with the failing command and its output in the brief |
| ruff, ty or pytest config changed, a `# noqa` or `# type: ignore` the user did not approve, a test skipped | the worker loosened a check to pass it | revert that part; ask the user if the check itself is wrong |
| a helper that already exists was rewritten under a new name | the brief did not name it | add it to `reuse`, dispatch again |
| a survivor marked `open` | the tests miss a fault | dispatch the test writer again with the survivor line, once |
| a failing example under `## Source bugs` | the tests found a bug in the source | report it to the user; route a fix to `pip-squeak` only after the user says how the behavior should be |
| `git apply` refuses a worker's change | two batches changed the same file | rerun `worker-plan check`; order the slices with `after` and redo the later one |
| a worker is blocked on the base commit | its worktree could not move to your commit: it has changes, or your branch does not contain the commit it started from | check that the commit exists and dispatch a new worker; when it happens again, tell the user about `worktree.baseRef: "head"` in the Claude Code settings |
| every check fails on a missing package | the fresh worktree is not set up | add the command to `setup_commands` |
