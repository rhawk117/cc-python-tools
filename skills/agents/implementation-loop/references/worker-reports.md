# Handling worker reports

Every worker ends with a fixed report. `pip-squeak` returns `## Status` (`done` or `blocked`), `## Changes`, `## Checks` and `## Blocked on`. `hypothetically` returns `## Tests`, `## Checks`, `## Survivors`, `## Source bugs` and `## Questions`. `snake-eyes` edits nothing; `reader-questions.md`, beside this file, says how to use its `<report>`. Trust the commands, not the summary: a worker that reports from memory of an earlier run is the most common way broken code is reported done.

## Done

1. Rerun every command under `## Checks`, with the paths shown there.
2. `worker-plan scope --slice SLICE`. A file outside the plan means the worker strayed: read its diff, then keep it by adding the file to the slice, or revert it.
3. Read `git diff -- FILES` against the slice's `behavior`. Read what the worker says it decided where the brief left room, and check it against the contract. When the change does something else, add what is wrong to the slice's `behavior` and dispatch it again.

A check that fails only in a file of another slice of the same wave is that slice's problem: rerun it once the wave is in.

## Partial

A report marked partial means the worker hit its turn limit. Read `git diff -- FILES`, then resume the worker, or split what is left into a new slice.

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

## Other things that go wrong

| Sign | What happened | Do |
| --- | --- | --- |
| a check under `## Checks` fails when you rerun it | the worker reported an earlier run | dispatch again with the failing command and its output in the brief |
| ruff, ty or pytest config changed, a `# noqa` or `# type: ignore` the user did not approve, a test skipped | the worker loosened a check to pass it | revert that part; ask the user if the check itself is wrong |
| a helper that already exists was rewritten under a new name | the brief did not name it | add it to `reuse`, dispatch again |
| a survivor marked `open` | the tests miss a fault | dispatch the test writer again with the survivor line, once |
| a failing example under `## Source bugs` | the tests found a bug in the source | report it to the user; route a fix to `pip-squeak` only after the user says how the behavior should be |
| two parallel slices left conflicting edits | the plan let two slices share a file | rerun `worker-plan check`; order the slices with `after` and redo the later one |
