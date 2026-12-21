---
name: fix-conventions
description: Finds convention violations in a Python codebase with this plugin's checkers (python-design source idioms, test-harness test idioms) and the repository's own instruction files (CLAUDE.md files, .claude/rules, AGENTS.md, Copilot instructions), triages them into a numbered report, asks which to fix, fixes the picked ones through the python-worker and property-test-writer agents, and verifies the result. Use when asked to audit, lint, clean up or enforce conventions or house rules, find idiom or style violations, bring code or tests in line with the instruction files, or fix what idiom-check or test-harness report, for a branch diff, a folder or a whole repository.
argument-hint: "[paths | --base REF]"
user-invocable: true
disable-model-invocation: false
allowed-tools:
  - Bash(conventions *)
  - Bash(worker-plan *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
compatibility: Needs uv and git. Runs this plugin's conventions, worker-plan, idiom-check and test-harness, and dispatches its python-worker and property-test-writer agents.
---

# Fix conventions

You hold the rules and make every judgment. The tools number findings, plan the fixes and recheck them; the workers make every edit. Nothing gets fixed until the user picks it.

## Tools

This plugin's `bin/` tools are on the Bash tool's PATH while the plugin is enabled: run them by name, from inside the repository. State goes to `.python-agent-tools/` at the repository root, which ignores itself in git.

| Command | Does |
| --- | --- |
| `conventions scan [PATHS] [--base REF]` | runs both checkers, numbers the findings, maps instruction files to the files they govern; exit 1 means open findings |
| `conventions add --path P --line N --rule NAME --message TEXT --instruction-file F [--write TEXT] [--severity error]` | records a finding you judged against an instruction file |
| `conventions leave N... --reason TEXT` | sets findings aside; the reason shows in the report |
| `conventions report [--format json]` | prints the record |
| `conventions plan --pick EXPR` | writes `.python-agent-tools/plan.yaml`: one slice per file, routed to the right agent |
| `worker-plan check`, `start`, `brief SLICE`, `scope [--slice SLICE]` | validates, baselines, briefs and scope-checks the plan |
| `conventions verify` | rescans the picked findings' files: fixed, still reported, new, and what to reread |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Settle the scope

Take it from the request: `--base main` (or the branch's base) for a branch, paths for a folder, nothing for the whole repository. When the request names none, ask with AskUserQuestion: branch diff, a path, or the whole repository. On a large repository, offer a path or the branch first: the scan is cheap, the triage is not.

## 2. Scan and judge

Run `conventions scan`, then judge before showing anything. `references/judging-findings.md` says how for each kind of finding.

- Read every flagged line in context. Set aside leads that do not apply with `leave` and a reason written for the user.
- For each instruction file the scan lists, read it with the files it `@import`s, note the conventions the checkers do not already cover, and check the files it governs. Record each violation with `add`. Past about ten governed files, dispatch `python-agent-tools:python-reader` once per convention, in parallel, for candidate `path:line` locations, then judge every candidate yourself.
- When a convention contradicts a checker rule, another instruction file or the repository's ruff or ty config, stop and ask the user which wins, naming both sources.

## 3. Report and ask

Run `conventions report` and show its output unchanged. Name any open finding whose fix would change a public signature, a dependency or tool config, since its worker will block on it. Then ask with AskUserQuestion: every open finding (`all`), errors only (`errors`), numbers, ranges or rule names the user types, or none. When one rule dominates, offer a few files of it first, to see the fix before it lands everywhere.

## 4. Plan

1. `conventions plan --pick EXPR` with the user's answer as written.
2. `worker-plan check`. Each problem names its slice:
   - a test slice with no `module`: read the test's imports and set `module` to the source file it tests; when it tests several, keep the module the findings are about.
   - anything else: fix `plan.yaml` by hand, keeping one slice per file.
3. Rerun `check` until it prints the waves, then `worker-plan start` to record the baseline.

## 5. Dispatch

Run the waves in order; slices in one wave run in parallel. For each slice, run `worker-plan brief SLICE` and hand its output unchanged to the slice's agent, listed as `python-agent-tools:python-worker` or `python-agent-tools:property-test-writer`. When a report comes back, follow `${CLAUDE_PLUGIN_ROOT}/skills/delegate-to-workers/references/worker-reports.md`.

## 6. Verify and report

1. `conventions verify`. A finding still reported goes back to its slice's agent once, with the verify line added to the brief. A new finding in a touched file is the fix's own regression: treat it the same way.
2. Reread every finding under "Recheck by reading" against its instruction file.
3. `worker-plan scope`. A file changed outside the plan is a worker that strayed: read the diff and keep or revert it with the user.
4. Run the project's tests.

Report in plain words:

- **Fixed**: the picked findings, by file.
- **Open**: anything still reported or blocked, with the question still to decide.
- **Left**: findings set aside or not picked, with the reasons.
- **Checks**: `verify`, `scope` and the test command, each with its summary line.
- **Source bugs**: failing examples the test writer found, or none.
