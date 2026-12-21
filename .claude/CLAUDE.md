# python-agent-tools: agent instructions

## Commands

Every command goes through `make`. Each target delegates to uv, prek or a script under `scripts/`.

- `make setup` installs the prek git hooks and syncs every workspace package and dependency group. A fresh clone has no git hook, so run it before the first commit.
- `make sync` syncs the workspace packages and dependency groups.
- `make format` runs the prek hooks in the `format` group on all files: the hygiene fixers, uv-lock, ruff fix and format, shfmt and mdformat.
- `make lint` runs the prek hooks in the `lint` group on all files: the hygiene checks, ruff check, ty and shellcheck.
- `make typecheck` runs ty alone.
- `make test` runs `pytest -q -m "unit or agents or smoke"`, with coverage.
- `make test.end-to-end` runs `pytest -q -m e2e`.
- `make pre-commit` runs every prek hook in `.pre-commit-config.yaml` on all files.
- `make check` runs lint, then test.
- `make idioms` runs the python-design idiom checker over `packages` and `tests`. A finding is a lead, not a verdict, so it is advisory and no hook runs it.
- `make idioms.verify` tests every idiom rule against its examples, the generated reference table, the checker's own code and the skill's templates. The `idiom-verify` prek hook runs it when a file under `skills/python-design` or `packages/idioms` changes.
- `make idioms.table` regenerates `skills/python-design/references/idioms.md` from the bundled `idioms.yaml`.
- `make harness.check` runs `test-harness check` over the tests. `.property-tests.yaml` at the root sets the rule severities. An error-level finding exits 1; the rules the suite still breaks are set to warning while it migrates, and no hook runs the check.
- `make harness.rules` regenerates `skills/pytest-hypothesis/references/rules.md` from the bundled `rules.yaml`.
- `make quality` runs every prek hook on all files, then `pytest -q -m "not integration"`, which matches CI's quality job.

## Stack

Python 3.14 (`requires-python` in `pyproject.toml`), uv, ruff, ty, pytest, mdformat and prek. `.github/workflows/ci.yml` sets up CI: `astral-sh/setup-uv` takes its uv version from the `UV_VERSION` repository variable, and `actions/setup-node` takes its Node version from the `NODE_VERSION` repository variable.

## Layout

- The plugin sits at the repository root, and `.claude-plugin/plugin.json` contains its manifest. The root `pyproject.toml` is both the plugin project and the uv workspace root, with members under `packages/`.
- `packages/core` (`python_agent_tools_core`) is the shared package for the workspace's tools. It holds the shared Python version types (`version.py`), the workspace error root and version errors (`exception.py`), and project `requires-python` resolution (`project.py`). `python-docs-mcp` depends on it as a workspace member.
- The plugin registers no hooks. `.claude/hooks/pyhooks.py` is the project's own hook script, a PEP 723 script that `.claude/settings.json` wires to Write, Edit and Read. ty does not check it, because `ty.toml` includes only `packages` and `tests`.
- `agents/peptalk.md` is the plugin's read-only stdlib documentation agent (haiku, high effort, 20 turns). It calls the `python-docs-mcp` tools the manifest registers, by their `mcp__plugin_python-agent-tools_python-docs-mcp__` names: Claude Code ignores `mcpServers` in plugin agent frontmatter. `tests/plugin/test_peptalk_agent.py` fails when the agent's tool list drifts from the server's tools.
- `skills/python-design` is the plugin's Python design skill (`python-agent-tools:python-design`): the design rules in `SKILL.md`, starter templates in `assets/templates`, and the generated `references/idioms.md`. Edit `packages/idioms/src/python_idioms/idioms.yaml` and run `make idioms.table`, never the table, which is why the mdformat hook excludes it.
- `packages/idioms` (`python_idioms`, distribution `python-idioms`) is the `idiom-check` CLI behind the python-design skill: `check` reports findings, `verify` tests the rules and `table` prints the reference.
- `packages/orchestration` (`worker_orchestration`, distribution `worker-orchestration`) holds the `conventions`, `suite-audit` and `worker-plan` CLIs in `cli/`, over `findings/` (audit records), `suites/` (test-suite candidates), `plans/` (work plans and briefs) and `workspace/` (git and state). It uses `python-idioms` and `test-harness` as libraries and keeps its state in `.python-agent-tools/` in the repository it runs on.
- `bin/` holds one sh wrapper per command. Claude Code puts it on the Bash tool's PATH while the plugin is enabled, so skills and agents call `idiom-check`, `test-harness`, `conventions`, `suite-audit` and `worker-plan` by name. The wrappers go through `scripts/run-tool.sh`, which installs the package under `~/.cache/python-agent-tools`, because the installed plugin folder can be read-only. In this checkout, use the `make` targets or `uv run`.
- `skills/implement`, `skills/enforce-conventions` and `skills/upgrade-tests` are orchestrator skills: each fans its reading out to `python-reader` as `skills/implement/references/reader-questions.md` describes, writes a work plan and dispatches `python-worker`, `property-test-writer`, `test-rewriter` (haiku, one small edit to one test file) and `python-reader` (haiku, answers one question, never edits). `tests/plugin/test_shipped_components.py` fails when one names an agent, command or path the plugin does not ship.
- `agents/python-worker.md` is the plugin's sonnet implementer for one scoped Python task: its `skills` frontmatter preloads `python-agent-tools:python-design`, and it proves the change with ruff, ty, the idiom checker and pytest. `tests/plugin/test_python_worker_agent.py` fails when the agent drifts from the shipped skill or a `${CLAUDE_PLUGIN_ROOT}` or `${CLAUDE_SKILL_DIR}` path stops resolving. The mdformat hook skips `agents/` because it escapes XML section tags such as `<output_format>` in agent prompts.
- `packages/harness` (`test_harness`, distribution `test-harness`) is the test-quality CLI behind the pytest-hypothesis skill: `check` matches the idiom rules in `idioms/rules.yaml` against test files, `rules` prints the rule table, `mutants` credits mutant kills to tests and `replay` re-applies past fix commits, both in a scratch git worktree. Its errors derive from `PythonAgentToolsError` in `exception.py`.
- `skills/pytest-hypothesis` is the plugin's Hypothesis-first testing skill (`python-agent-tools:pytest-hypothesis`). It runs `test-harness` by name. `references/rules.md` is the output of `test-harness rules`: edit `rules.yaml` and run `make harness.rules`, never edit the table, which is why the mdformat hook excludes it.
- `agents/property-test-writer.md` is the plugin's sonnet test writer for one module: its `skills` frontmatter preloads `python-agent-tools:pytest-hypothesis`, and it proves the tests with pytest, `test-harness check` and a mutation run. `tests/plugin/test_property_test_writer_agent.py` fails when the agent or skill drifts, a `${CLAUDE_PLUGIN_ROOT}` or `${CLAUDE_SKILL_DIR}` path stops resolving, or `references/rules.md` differs from the bundled rules.
- `packages/docs` holds the `python-docs-mcp` server (`python_docs_mcp`), which `mcp-servers/python-docs-mcp.json` launches with uv. It serves Python documentation search and reading tools.
- Read `.claude/rules/python.md` before writing Python and `.claude/rules/testing.md` before writing tests. Both load on their own when you touch a matching file.

## Conventions

- Commit subjects follow Conventional Commits as the history does: `type(scope): subject`, with the subject in lowercase imperative and no closing period. The types in use are feat, fix, refactor, test, ci, build, style and docs.
- The plugin version lives in both `pyproject.toml` and `.claude-plugin/plugin.json`. `tests/plugin/test_release_metadata.py` fails when they differ, and the release workflow (`.github/workflows/cd.yml`) bumps both.

## Boundaries

- Always: run the Verification commands before calling work done.
- Ask first: edits to `pyproject.toml`, `uv.lock`, `ruff.toml`, `pytest.toml` and `ty.toml`, which `.claude/settings.json` lists under `permissions.ask`; version bumps, which the release workflow owns; changes to `.claude/settings.json` or `.claude/hooks/pyhooks.py`, because every session runs the hooks they define.
- Never: weaken the ruff or ty configuration; hand-edit `uv.lock`, which the uv-lock hook regenerates.

## Verification

`.github/workflows/ci.yml` defines CI's quality job, which runs every prek hook on all files and then the tests. Match it with `make pre-commit`, then `uv run pytest -q -m "not integration"`, because `make test` skips the e2e tests and the unmarked tests that CI runs. CI's integration job runs `pytest -q -m integration`. `make check` is the faster local loop, but it skips the `format` group (the hygiene fixers, uv-lock, shfmt and mdformat), so it can pass where CI fails.

## Claude Code

- Inside the Bash sandbox, whole-tree checks (`make lint`, `make check`, `make pre-commit`) can fail on sandbox mount points such as `.mcp.json` or `.claude/skills`, which show up as character devices. `.claude/settings.json` denies `Edit(uv.lock)`, so the sandbox mounts `uv.lock` read-only and `uv lock`, `uv add` and the uv-lock hook must run outside it. A failure that names one of those paths comes from the sandbox, not the repository: report it rather than changing code to get past it.
- The project hooks run on every tool call: before a Write or Edit, a check asks for approval when the change adds a lint or type suppression; after it, the formatter runs; after a Read, ruff and ty report diagnostics on the file.
