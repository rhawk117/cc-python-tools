# python-agent-tools

A Claude Code plugin for working on Python code. It adds skills that write, review and test
Python through small worker agents, hooks that ask before risky edits and commands, and MCP
servers for standard library documentation and facts about your code.

## Requirements

- [uv](https://docs.astral.sh/uv/), installed and on your `PATH`, and git. The plugin's tools
  require Python 3.14 or newer.
- A project managed by uv: it has a `uv.lock`, a `uv.toml` or a `[tool.uv]` table. Elsewhere,
  `worker-plan project`, which `implementation-loop`, `review-python`, `enforce-conventions`,
  `upgrade-tests` and `upgrade-python` run first, stops them with this message:

```text
worker-plan: only uv projects are supported: <root> has no uv.lock, uv.toml or [tool.uv] table; run `uv lock` there to create uv.lock
```

`worker-plan project` starts at the folder it is given (the working folder by default, or the
one `--root` names) and walks up through its parents. Inside a git repository the walk stops at
the repository root. It takes the first folder with a `uv.lock`, or else the first with a
`uv.toml` or a `[tool.uv]` table. It prints `git repository: yes` or `no` for the folder it was
given, then `project folder: FOLDER`, the check commands and the check kinds the project lacks.

`automate-task` also works in a folder with no project.

Supported platforms: Linux and macOS. The plugin was tested on Linux only; no run was made on
macOS or on Windows. The hooks and the commands (`worker-plan`, `conventions`, `suite-audit`,
`idiom-check`, `test-harness` and `python-upgrade`) are started by POSIX shell scripts, so they do not run on
Windows. The script checker and the scripts `automate-task` generates start through `uv run`
instead. The checker has a branch for Windows, which was never run there.

## Install

Load a checkout of this repository, where `PATH` is its folder:

```sh
claude --plugin-dir PATH
```

## Skills

| Skill | What it does | Use it when |
| --- | --- | --- |
| `python-agent-tools:workflow` | Takes any Python task, asks how deep to go (Light, Standard or Heavy) and runs it to a final report, handing scripts, audits, reviews and suite upgrades to the skill that fits | You have a task and do not want to pick a skill. Only you can start it, by name |
| `python-agent-tools:design-contract` | Agrees public types, signatures and errors with you and writes them to a contract file, editing no code | Rules or expected failures must be settled before coding |
| `python-agent-tools:review-python` | Reviews maintainability, writes a report with checked citations and plans the fixes you pick | You want a diff, a path or the project reviewed |
| `python-agent-tools:enforce-conventions` | Finds breaches of the checkers and your instruction files and fixes the ones you pick | You want code or tests brought in line with house rules |
| `python-agent-tools:upgrade-tests` | Fixes a test suite under one approved plan, keeps the tests that pin fixed bugs, and checks that it ends no worse and no heavier | A suite is slow, flaky, brittle, copy-pasted or misses bugs |
| `python-agent-tools:upgrade-python` | Moves a project to a newer Python: checks every package first, asks about the free-threaded build, maps what each version changed onto your code and applies what you approve | You want a newer Python version, one step or several at once. Only you can start it, by name |
| `python-agent-tools:automate-task` | Turns a repeated task into one checked Python script with its own dependencies | You do something by hand again and again |

Five more skills are for agents. They are not in the `/` menu; Claude loads them when a request
fits, and the plugin's agents preload all but the first:

| Skill | What it does | Claude loads it when |
| --- | --- | --- |
| `python-agent-tools:implementation-loop` | Plans a change in slices and dispatches worker agents to make it | A change spans several files or steps |
| `python-agent-tools:tasteful-python` | Design rules, templates and the `idiom-check` command | Writing, reviewing or refactoring Python |
| `python-agent-tools:property-based-testing` | Hypothesis-first testing rules and the `test-harness` command | Writing or judging pytest tests |
| `python-agent-tools:python-facts` | How to use `collect_python_facts` and `map_python_calls` | Surveying a module or finding who uses a name |
| `python-agent-tools:check-citations` | How to use `check_citations` | A report cites lines of Python code |

## How a change runs

To start one, run `/python-agent-tools:workflow` with the task, or describe the change to Claude.
`implementation-loop` runs a recipe of stages. `workflow` picks them from the depth you choose;
without it, `implementation-loop` asks which ones to run:

1. **contract**: agree the public interface first.
2. **build**: workers write the code in their own git worktrees, a few slices each.
3. **tests**: property tests for the code that was built.
4. **review**: a maintainability review, with the findings you pick fixed.

`implementation-loop`, `review-python`, `enforce-conventions`, `upgrade-tests`, `upgrade-python`
and `automate-task` also ask which conventions to follow. They ask on every run and never carry the answer over to the
next one (`automate-task` outside a project uses `plugin` without asking):

- `plugin-where-silent`: your project's instruction files decide wherever they speak, and the
  plugin's rules decide where they are silent.
- `project`: only your project's instruction files decide; the plugin's rules are not applied.
- `plugin`: the plugin's rules decide.

## Hooks

| Hook | When it runs | What it does | Asks? |
| --- | --- | --- | --- |
| `suppressions` | Before a Write or Edit of a `.py` or `.pyi` file | Checks for an added suppression comment: `noqa` (also `ruff: noqa` and `flake8: noqa`, with optional codes), `type: ignore`, `ty: ignore`, `pyright: ignore` and `mypy: ignore` (with optional `[codes]`), `ruff: ignore`, `ruff: disable` and `ruff: file-ignore` (with `[codes]`), `pylint: disable=`, `pylint: disable-next=` and `pylint: skip-file`, `pyright: basic` or `pyright: RULE=false` (or `=none`), and `mypy: disable-error-code=` and `mypy: ignore-errors` | Yes |
| `settings` | Before a Write or Edit of `pyproject.toml`, `uv.toml`, `ruff.toml`, `.ruff.toml`, `ty.toml`, `pytest.toml`, `.pytest.toml`, `pytest.ini` or `.pytest.ini`, in any folder | In `pyproject.toml`, checks changes to the dependencies, the dependency groups and the `uv`, `ruff`, `ty` and `pytest` tables; in the other files, any change. Also asks for a settings file it cannot parse (TOML, or INI for the `.ini` files) | Yes |
| `shell` | Before a Bash command | Catches `uv add` and `uv remove`; in a uv project, tells Claude to use `uv run python` instead of bare `python` | For `uv add` and `uv remove` |
| `format` | After a Write or Edit of a `.py` or `.pyi` file inside the project folder (`CLAUDE_PROJECT_DIR`, else the working folder) | Runs `ruff format --force-exclude` with the `bin/ruff` of the nearest `.venv`, or of `UV_PROJECT_ENVIRONMENT` when it is set, in a uv project whose formatter is ruff. Skips the file when no such ruff exists, when another formatter is configured and ruff has no `format` table, or when ruff cannot start. It notes a formatted file and reports a failed run. It never syncs or locks | No |

Limits to know about:

- A hook that asks refuses the edit or command when nobody can answer, as in an unattended run.
- The hooks start uv on every Write and Edit and on every Bash command, Python or not.
- A missing uv turns the hooks off silently.
- The hooks and the commands do not run on Windows; see Requirements for the supported platforms.

## Agents

- `peptalk`: answers standard library questions from the official documentation.
- `snake-eyes`: answers one question about your code with `path:line` facts.
- `guido-says`: reviews a scope for maintainability, sending `snake-eyes` for the facts it needs, and returns findings.
- `pip-squeak`: writes scoped pieces of Python in a git worktree of its own and checks them.
- `hypothetically`: writes Hypothesis property tests, or makes planned one-file test changes, in a git worktree of its own.

## MCP servers

- `python-docs-mcp`: `search_python_docs`, `read_python_docs`.
- `python-facts-mcp`: `collect_python_facts`, `map_python_calls`, `check_citations`.

## Working files

Plans, contracts and review reports go to `.python-agent-tools/` in your project. The folder
ignores itself in git.

## Development

`make setup` prepares a checkout, `make check` lints and tests, and `make quality` runs every
hook and the tests of CI's quality job. See [.claude/CLAUDE.md](.claude/CLAUDE.md) for the
rest.
