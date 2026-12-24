---
name: upgrade-python
description: >-
  Moves a uv project from one Python version to a newer one, one version or several at once. Checks
  first that every package it uses supports the target and names the one that does not, asks about the
  free-threaded build when the packages allow it, builds a feature matrix of what each version removed,
  changed and added against this codebase, then applies the changes you approve: removed modules,
  version settings, and newer idioms such as frozendict for MappingProxyType.
argument-hint: "[target version]"
user-invocable: true
disable-model-invocation: true
allowed-tools:
  - Bash(python-upgrade *)
  - Bash(worker-plan *)
  - Bash(conventions *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
  - Bash(uv python list *)
  - Write
compatibility: >-
  Needs uv, git and network access to pypi.org and docs.python.org. Runs this plugin's python-upgrade,
  worker-plan and idiom-check, and dispatches its snake-eyes, peptalk and pip-squeak agents.
---

# Upgrade Python

The target: $ARGUMENTS

You decide and edit; `python-upgrade` checks, readers look. These rules hold for the whole run:

- **Packages come first.** Nothing in the project changes until step 2 says every package supports the target and the user has approved the matrix in step 5.
- **What a version changed comes from its documentation**, through `python-upgrade changes`, its What's New page or `peptalk`, never from memory. This skill has to work for versions released after you were trained.
- **A newer idiom is a change of behavior until a reader shows it is not.** Change a place only when the entry's `ask` question was answered yes for that place.
- **Do not ask what the request already answers.** An answer or approval written in the request counts as given.
- When `worker-plan` or `python-upgrade` exits 2, it could not run: give the user its message and stop.

## 1. Settle the jump

1. `worker-plan project`. When it exits with an error, stop with its message. Otherwise keep its `project folder:` line, the check commands and any `missing: KIND` line, and run everything below in that folder.
2. `git status --short`. With uncommitted changes, ask the user to commit or stash them first.
3. Read `requires-python`: its lower bound is the old minimum. Take the target from the request. When it names none, show what `uv python list` offers above the old minimum and ask, recommending the newest stable release. Say so when the target is a pre-release.
4. Run the check commands on the current version and keep the results. A check that already fails is the user's to know about now, not after the upgrade.

## 2. Check the packages

Run `python-upgrade packages TARGET`. Its last line is the verdict:

- **SUPPORTED**: go on. Keep the "Needs an update first" list: those packages move with the version.
- **OPEN**: nothing forbids the target, but a package would be built from source or is not on the public index. Name each one and what it means, and ask whether to go on.
- **BLOCKED**: stop. Name each package and its reason as printed, such as `pythonnet 3.0.5 declares requires-python <3.14,>=3.7`, and the highest version every package allows. When the project pins that package, look up on PyPI whether a newer release supports the target, and say what you found. Then ask: go to that highest version instead, replace or drop the package, or stop. Change nothing before the answer. When nobody can answer, end the run here with that report.

Deployment on another platform needs its own check: `--platform manylinux_2_28_aarch64`, for example, when CI or a Dockerfile names one.

## 3. Ask about the free-threaded build

Only when the target is compatible and has a free-threaded build. Skip the question when the request answers it, but still report what you found.

1. Take the packages from the "Blocks free-threaded" list and the "States free-threading" column of step 2.
2. Dispatch one `python-agent-tools:snake-eyes`: "Where does this code start threads, thread pools or processes, and which of that work is Python code using the CPU rather than waiting?" and a second: "Which module-level or shared objects are changed from more than one thread, and what guards each?"
3. Read `https://docs.python.org/TARGET/howto/free-threading-python.html` for what the build costs in that version.

**A package blocks it**: do not ask. Tell the user the free-threaded build is out, which package blocks it and why: only wheels for the normal build, no wheel, or unknown.

**Nothing blocks it**: ask with AskUserQuestion, and put both sides in the question. The gain is CPU-bound threads that run in parallel, so say whether this code has any. The costs are the ones that page states for the target: as a rule slower single-threaded code and more memory, not less. Recommend it only when a reader found threads that would gain. A package that does not state its support can turn the GIL back on at import, so name those.

On yes, the version becomes `TARGETt` in `.python-version` and CI, and step 7 checks that the GIL stays off.

## 4. Build the feature matrix

Write it to `.python-agent-tools/upgrade/matrix.md`, one row for each change that this code meets:

| Change | Since | Kind | Where | Safe? | Action | Source |
| --- | --- | --- | --- | --- | --- | --- |
| `MappingProxyType` to `frozendict` | 3.15 | idiom | `src/app/rates.py:12` | yes: literal, never changed | replace | catalog |

Kind is `removed`, `behavior`, `idiom`, `backport` (a package the standard library now replaces) or `setting`.

1. **What changed.** Run `python-upgrade changes TARGET --since OLD_MINIMUM`. It covers every version in between, so one jump over several versions gets one matrix. For each `NOT COVERED` line, fetch that What's New page and write down its entries in the same shape: `removed`, `behavior` and `idioms`, each idiom with the `ask` question that decides whether a place is safe. Read the page's sections on removals, porting and changed behavior in full, not only its highlights.
2. **Where this code meets it.** Search the whole project for the `look_for` names yourself and drop the entries with no hit. Include code that no test runs, because that is what breaks in production. For what a search cannot settle, dispatch `python-agent-tools:snake-eyes` in parallel, one question each, written as `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/reader-questions.md` describes. Always send one for each group of idiom hits, with the entry's `ask` question and the lines.
3. **What to write instead.** Always dispatch `python-agent-tools:peptalk`, even for one replacement the catalog already names. Reading the symbol pages yourself does not replace it: that confirms the replacement and skips the question about the modules below. Give it the target version and up to a dozen symbols each: "In Python TARGET, does each of these exist, with this signature, and what do the docs say to use instead?" Send it every replacement you mean to use, and the standard library modules this code relies on most, asking what changed in them since the old minimum: that finds what the catalog lacks. It reads symbol pages, not What's New pages.
4. **Settings.** Add the lines `python-upgrade settings TARGET` marks OLD. Some name an old version on purpose, such as a CI matrix.

A place whose answer is no stays as it is, and its row says why: a `MappingProxyType` over a dict that changes later is a live view, and a `frozendict` would freeze it.

## 5. Get approval

Show the matrix, then make one AskUserQuestion call that holds:

- **Changes**: all safe rows (recommended), only what the target needs to run (`removed`, `behavior`, `setting`), or a choice of rows.
- **Minimum version**: raise it to the target (recommended for an application), or keep the old versions supported. Keeping them drops the `idiom` and `backport` rows, because the old versions cannot run those.
- **Conventions** for new code: `plugin-where-silent` (recommended), `project` or `plugin`, as in this plugin's other skills.

## 6. Apply

Load `python-agent-tools:tasteful-python` before the first edit. Work in this order, run the check commands after each part, and commit each part once they pass, unless the repository's rules say otherwise:

1. **On the old version**: the `removed` and `behavior` rows whose replacement works there too. A failure now is the edit's fault and not the new version's. When no test runs a line you are about to change, write one first and see it pass on the old code: it then proves that the replacement behaves the same.
2. **The version**: the settings, then `uv lock` and `uv sync`, upgrading the packages step 2 listed with `--upgrade-package`. Run every check on the target. Never edit `uv.lock` by hand.
3. **On the new version**: the `idiom` and `backport` rows. Give the ones with a `ruff` rule to ruff first, `uv run ruff check --select UP --fix`, and read its diff.

A tool can lag behind Python: when ruff, ty or mypy rejects the target, set the newest version it accepts and put it in the report.

Edit three files or fewer yourself. For more, write the rows as slices in `.python-agent-tools/plan.yaml`, in the format of `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/plan-format.md`, run `worker-plan check` until it passes, and follow `## Enter at build` of `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md`, which sends them to `pip-squeak`. Put each row's answer in its brief, so the worker knows which places to leave alone.

## 7. Verify and report

1. Run every check command on the target, and `uv run python --version` to prove which one ran.
2. Import every module of the project once on the target. Tests do not reach all of them. Skip a module that does work when imported, and name it in the report.
3. `python-upgrade packages TARGET` and `python-upgrade settings TARGET` again. Explain each line still marked OLD.
4. With the free-threaded build, import every dependency and check that `sys._is_gil_enabled()` is false. When it is true, name the package that turned the GIL on.

Report in plain words:

- **Moved**: from which version to which, and the build.
- **Changed**: each row applied, by kind, with what replaced what and the version that forced it.
- **Kept**: each place left as it was, and why.
- **Packages**: what was updated, and what blocks the free-threaded build.
- **Lagging tools**: each tool that does not accept the target yet, and the version it is set to.
- **Checks**: each command with its summary line, before and after, and what was not run.
- **For the catalog**: when step 4 met a `NOT COVERED` version, its entries as one YAML block under `versions:`, in the shape `python-upgrade changes` prints, for the user to add to `packages/upgrade/src/python_upgrade/assets/python-changes.yaml` in the plugin's repository.
