# Cutting slices

A slice is the smallest change a worker can finish and prove on its own. Workers run with only their brief and the repository's CLAUDE.md files, and stop at the first thing they would have to guess. Cut so they never have to.

## Size

- One behavior, stated so a test can check it. Two behaviors that could fail separately are two slices.
- The files that behavior needs and no others, usually one to three. A slice that touches five files is usually two slices.
- Roughly what a reviewer reads in one sitting: well under two hundred changed lines.

## Order

- Contracts first. A slice that adds a Protocol, a value type or an options object runs before every slice that consumes it, and those consumers name it under `reuse`.
- One writer per file at a time. Two slices may change the same file only when one runs `after` the other; `worker-plan check` reports any that do not.
- Tests after code. A `hypothetically` slice runs after every slice that changes its module; otherwise its mutation run measures code that is about to change.
- A slice is not a worker. Two or three related slices go to one worker, which does them in order, so cut by behavior and leave the grouping to `### Dispatch` in `recipe.md`.
- Independent slices sit in the same wave. Do not add `after` for ordering that only feels tidy: it costs a wave.

## Writing a slice

- `behavior`: what the code does when done, in terms of inputs and outputs, not the steps to get there. "`store_uploads` returns a receipt holding every stored upload and every rejected upload's problem; one rejection does not stop the rest."
- `done_when`: a command and its expected result. "`uv run pytest -q tests/unit/uploads` passes, including a test that one oversized upload does not stop the others." Prose such as "works correctly" gives the worker nothing to run.
- `reuse`: each existing name the slice must call or extend, with its file. Name the fake or fixture the tests should use.
- `files`: every file the slice may change or create. A new file the worker must create goes here too; anything else it creates shows up as outside the plan. When the repository limits file length and a test file is near the limit, name the second file the new tests go to.
- When the plan has a contract, ask for nothing the contract does not hold. An extra requirement can block the worker on a problem nobody asked it to solve.

## Fixing findings

`conventions plan` cuts these slices. Source files of one folder share a slice, and so do the test files of one module, up to five files (`--files-per-slice N`) and twenty findings. The size rule above does not apply to them: many small fixes of the same kind are one job. Lower N when the fixes need thought, and raise it when one rule repeats.

## Moving files

A move breaks every importer at once, so cut by package and not by file:

- One slice per package. Its `files` hold every old path, every new path and every file that imports a moved module, in that package and outside it.
- `behavior` lists each move as `old path -> new path`, and says that nothing else changes.
- Packages that import each other run in waves, the imported one first.
- Put the commands the package ships in `behavior_commands`. Leave `worker-plan definitions` out of `done_when`: it compares against the baseline in your checkout, which a worker's worktree does not have, so you run it after bringing the batch back.
- Find config and documents that name the old paths with a reader before the plan, and give them a slice of their own.

## When to cut again

- A worker blocks because the slice holds a decision: split the decision into its own question for the user, then re-brief.
- A slice fails its done check twice from the same angle: it is too big or its behavior is unclear. Split it or rewrite `behavior`, then dispatch the new slices.
- An earlier wave changed what a later slice assumed: rewrite that slice's `behavior` and `reuse` before its wave starts, and rerun `worker-plan check`.
