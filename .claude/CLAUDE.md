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
- `make idioms` runs the tasteful-python idiom checker over `packages` and `tests`. A finding is a lead, not a verdict, so it is advisory and no hook runs it.
- `make idioms.verify` tests every idiom rule against its examples, the generated reference table, the checker's own code and the skill's templates. The `idiom-verify` prek hook runs it when a file under `skills/agents/tasteful-python` or `packages/idioms` changes.
- `make idioms.table` regenerates `skills/agents/tasteful-python/references/idioms.md` from the bundled `idioms.yaml`.
- `make harness.check` runs `test-harness check` over the tests. `.property-tests.yaml` at the root sets the rule severities. An error-level finding exits 1; the rules the suite still breaks are set to warning while it migrates, and no hook runs the check.
- `make harness.rules` regenerates `skills/agents/property-based-testing/references/rules.md` from the bundled `rules.yaml`.
- `make quality` runs every prek hook on all files, then `pytest -q -m "not integration"`, which matches CI's quality job.

## Stack

Python 3.14 (`requires-python` in `pyproject.toml`), uv, ruff, ty, pytest, mdformat and prek. `.github/workflows/ci.yml` sets up CI: `astral-sh/setup-uv` takes its uv version from the `UV_VERSION` repository variable, and `actions/setup-node` takes its Node version from the `NODE_VERSION` repository variable.

## Layout

- The plugin sits at the repository root, and `.claude-plugin/plugin.json` contains its manifest. The root `pyproject.toml` is both the plugin project and the uv workspace root, with members under `packages/`.
- `packages/core` (`python_agent_tools_core`) is the shared package for the workspace's tools. It holds the shared Python version types (`schemas/version.py`), the workspace error root and version errors (`core/exception.py`) and, in `services/`, project `requires-python` resolution (`project.py`), uv project and tool detection (`toolchain.py`), paths held inside the project (`ProjectRoot` in `project_root.py`), the file walk that skips what `.gitignore` files ignore (`ProjectWalker` in `gitignore.py`) and code fence tracking (`fences.py`). Every tool that walks a project's files uses `ProjectWalker` and passes its own extra skips as `default_patterns`; never add a hard-coded skip list. Every other package under `packages/` depends on it as a workspace member.
- `hooks/hooks.json` ships four hooks, each running `scripts/run-hook.sh MODE`, which starts `scripts/hook.py` with `uv run` and exits 0 when uv is missing or the hook fails. `packages/hooks` (`python_agent_hooks`) implements the modes: `suppressions` and `settings` ask before a Write or Edit, `shell` asks before `uv add` or `uv remove` and notes bare `python` on Bash, and `format` runs ruff after a Write or Edit. `tests/plugin/test_hooks_manifest.py` pins the declarations.
- `.claude/hooks/pyhooks.py` is the project's own hook script, a PEP 723 script that `.claude/settings.json` runs after a Read only. ty does not check it, because `ty.toml` includes only `packages` and `tests`.
- `agents/peptalk.md` is the plugin's read-only stdlib documentation agent (haiku, high effort, 20 turns). It calls the `python-docs-mcp` tools the manifest registers, by their `mcp__plugin_python-agent-tools_python-docs-mcp__` names: Claude Code ignores `mcpServers` in plugin agent frontmatter. `tests/plugin/test_peptalk_agent.py` fails when the agent's tool list drifts from the server's tools. No other agent gets the docs tools, which `tests/plugin/test_shipped_components.py` checks.
- `skills/agents/` holds the skills only agents use: `check-citations`, `implementation-loop`, `property-based-testing`, `python-facts` and `tasteful-python`. They set `user-invocable: false`, and `.claude-plugin/plugin.json` lists the folder under `skills`, because the default scan reads only `skills/NAME/SKILL.md`.
- `skills/agents/tasteful-python` is the plugin's Python design skill (`python-agent-tools:tasteful-python`): the design rules in `SKILL.md`, starter templates in `assets/templates`, and the generated `references/idioms.md`. Edit `packages/idioms/src/python_idioms/assets/idioms.yaml` and run `make idioms.table`, never the table, which is why the mdformat hook excludes it.
- `packages/idioms` (`python_idioms`, distribution `python-idioms`) is the `idiom-check` CLI behind the tasteful-python skill and owns the rule shape (`schemas/rules.py`) and example check (`services/examples.py`) that `test-harness` shares: `check` reports findings, `verify` tests the rules and `table` prints the reference.
- `packages/orchestration` (`worker_orchestration`, distribution `worker-orchestration`) holds the `conventions`, `suite-audit` and `worker-plan` CLIs in `cli/`, over `services/findings/` (audit records), `services/suites/` (test-suite candidates) and `services/plans/` (work plans and briefs), with git in `adapters/` and saved state in `stores/`. It uses `python-idioms` and `test-harness` as libraries and keeps its state in `.python-agent-tools/` in the repository it runs on.
- `bin/` holds one sh wrapper per command. Claude Code puts it on the Bash tool's PATH while the plugin is enabled, so skills and agents call `idiom-check`, `test-harness`, `conventions`, `suite-audit` and `worker-plan` by name. The wrappers go through `scripts/run-tool.sh`, which installs the package under `~/.cache/python-agent-tools`, because the installed plugin folder can be read-only. In this checkout, use the `make` targets or `uv run`.
- `skills/agents/implementation-loop` owns the recipe (contract, build, tests, review) in `references/recipe.md`. `enforce-conventions`, `upgrade-tests` and `automate-task` enter its `## Enter at build` section, `review-python` hands `implementation-loop` a plan to start there, and `design-contract` writes the contract file. The orchestrators send reading to `snake-eyes` (haiku, answers one question, never edits), as `skills/agents/implementation-loop/references/reader-questions.md` describes, and edits to `pip-squeak` and `hypothetically`, which also takes the one-change test slices `suite-audit plan` writes. `tests/plugin/test_shipped_components.py` fails when a skill or agent names an agent, command or path the plugin does not ship, or when an agent leaves out `model`, `effort` or `maxTurns` or lists an MCP tool no server provides.
- `skills/workflow` is the front door only a user can start (`disable-model-invocation: true`). It routes a task to the skill that fits, asks for a depth (Light, Standard, Heavy) and maps it to `implementation-loop` stages, which takes those answers instead of asking again. Its `claude plugin eval` cases are in `evals/skills/workflow`.
- `evals/skills/SKILL_NAME/CASE` and `evals/agents/AGENT_NAME/CASE` hold the `claude plugin eval` cases, grouped by the skill or agent they test. A case's `fixture.sh` builds the project it starts from and runs only with `--scaffold`.
- `agents/guido-says.md` is the opus read-only maintainability reviewer that `review-python` dispatches. It sends `snake-eyes` for the facts it needs; Claude Code ignores the type in a subagent's `Agent(...)` entry, so its prompt is what limits it to that agent. `tests/plugin/test_review_agents.py` fails when it or `snake-eyes` drifts from the MCP servers' tool names or gains an editing tool.
- `agents/pip-squeak.md` is the plugin's sonnet implementer for scoped Python tasks. It takes several briefs at once and works in its own git worktree, whose uncommitted changes the caller brings back. Its `skills` frontmatter preloads `python-agent-tools:tasteful-python`, and it proves the change with ruff, ty, the idiom checker and pytest. `tests/plugin/test_pip_squeak_agent.py` fails when the agent drifts from the shipped skill or a `${CLAUDE_PLUGIN_ROOT}` or `${CLAUDE_SKILL_DIR}` path stops resolving. The mdformat hook skips `agents/` because it escapes XML section tags such as `<output_format>` in agent prompts.
- `packages/harness` (`test_harness`, distribution `test-harness`) is the test-quality CLI behind the property-based-testing skill: `check` matches the idiom rules in `assets/rules.yaml` against test files, `rules` prints the rule table, `mutants` credits mutant kills to tests and `replay` re-applies past fix commits, both in a scratch git worktree. Its errors, in `core/exception.py`, derive from the core package's `PythonAgentToolsError`.
- `skills/agents/property-based-testing` is the plugin's Hypothesis-first testing skill (`python-agent-tools:property-based-testing`). It runs `test-harness` by name. `references/rules.md` is the output of `test-harness rules`: edit `rules.yaml` and run `make harness.rules`, never edit the table, which is why the mdformat hook excludes it.
- `agents/hypothetically.md` is the plugin's sonnet test writer. It takes several briefs at once, one module each, and works in its own git worktree as `pip-squeak` does. Its `skills` frontmatter preloads `python-agent-tools:property-based-testing`, and it proves the tests with pytest, `test-harness check` and a mutation run. `tests/plugin/test_hypothetically_agent.py` fails when the agent or skill drifts, a `${CLAUDE_PLUGIN_ROOT}` or `${CLAUDE_SKILL_DIR}` path stops resolving, or `references/rules.md` differs from the bundled rules.
- `packages/docs` holds the `python-docs-mcp` server (`python_docs_mcp`), which `mcp-servers/python-docs-mcp.json` launches with uv. It serves Python documentation search and reading tools.
- `packages/facts` holds the `python-facts-mcp` server (`python_facts_mcp`), which `mcp-servers/python-facts-mcp.json` launches with uv. It serves `collect_python_facts`, `map_python_calls` and `check_citations`, which `snake-eyes` calls; `guido-says` and `review-python` call `check_citations`. How to use them is written once, in `skills/agents/python-facts` and `skills/agents/check-citations`: the agents preload the skill of each facts tool they list, which `tests/plugin/test_shipped_components.py` checks, and `review-python` reads the second by path.
- Read `.claude/rules/python.md` before writing Python and `.claude/rules/testing.md` before writing tests. Both load on their own when you touch a matching file.

## Conventions

- Commit subjects follow Conventional Commits as the history does: `type(scope): subject`, with the subject in lowercase imperative and no closing period. The types in use are feat, fix, refactor, test, ci, build, style and docs.
- The plugin version lives in both `pyproject.toml` and `.claude-plugin/plugin.json`. `tests/plugin/test_release_metadata.py` fails when they differ, and the release workflow (`.github/workflows/cd.yml`) bumps both.

## Boundaries

- Always: run the Verification commands before calling work done.
- Ask first: edits to `pyproject.toml`, `ruff.toml`, `pytest.toml`, `ty.toml` and `CLAUDE.md`, which `.claude/settings.json` lists under `permissions.ask`; version bumps, which the release workflow owns; changes to `.claude/settings.json`, `.claude/hooks/pyhooks.py`, `scripts/run-hook.sh`, `scripts/hook.py` or `packages/hooks`, because every session here runs those hooks.
- Never: weaken the ruff or ty configuration; hand-edit `uv.lock`, which the uv-lock hook regenerates.

## Verification

`.github/workflows/ci.yml` defines CI's quality job, which runs every prek hook on all files and then the tests. Match it with `make pre-commit`, then `uv run pytest -q -m "not integration"`, because `make test` skips the e2e tests and the unmarked tests that CI runs. CI's integration job runs `.github/scripts/cc-plugin-checker.sh` and `pytest -q -m integration`. `make check` is the faster local loop, but it skips the `format` group (the hygiene fixers, uv-lock, shfmt and mdformat), so it can pass where CI fails.

## Claude Code

- Inside the Bash sandbox, whole-tree checks (`make lint`, `make check`, `make pre-commit`) can fail on sandbox mount points such as `.mcp.json` or `.claude/skills`, which show up as character devices. `.claude/settings.json` denies `Edit(uv.lock)`, so the sandbox mounts `uv.lock` read-only and `uv lock`, `uv add` and the uv-lock hook must run outside it. A failure that names one of those paths comes from the sandbox, not the repository: report it rather than changing code to get past it.
- `.claude/settings.json` wires three hooks: before a Write or Edit, `scripts/run-hook.sh suppressions` asks for approval when the change adds a lint or type suppression; after it, `scripts/run-hook.sh format` formats the file; after a Read, `.claude/hooks/pyhooks.py` reports what ruff and ty find. The plugin's `settings` and `shell` modes are not wired there.
