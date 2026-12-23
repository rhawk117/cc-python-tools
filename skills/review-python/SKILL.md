---
name: review-python
description: >-
  Reviews Python for maintainability with checked citations: asks for the scope and the conventions
  to follow, runs the project check and the checkers, sends snake-eyes agents for facts and one
  guido-says, writes one report under .python-agent-tools/reviews/, calls it finished only after
  check_citations passes it, then asks which findings to fix and hands the picked ones to
  implementation-loop as a work plan. Edits no project code.
when_to_use: >-
  Use when asked to review Python for maintainability, design smells or convention drift, for a
  branch diff, a path or the whole project, or before a change is built. Also usable as the last
  stage of implementation-loop. Not for fixing code without picked findings and not for writing
  tests.
argument-hint: "[--base REF | paths]"
allowed-tools:
  - Bash(conventions *)
  - Bash(worker-plan *)
  - Read
  - Grep
  - Glob
  - AskUserQuestion
  - Write
  - mcp__plugin_python-agent-tools_python-facts-mcp__check_citations
---

# Review Python

You make every judgment. The readers collect facts, the reviewer returns findings, and the tools number, plan and check them. Nothing is fixed until the user picks it.

This skill edits no project code. It writes only three kinds of file, through Write: the report under `.python-agent-tools/reviews/`, the plan file `.python-agent-tools/plan.yaml`, and `.python-agent-tools/.gitignore` when it is missing. Write is for those files only. The skill sets no `disallowed-tools`, so this rule is stated here and holds for you.

## Tools

| Command | Does |
| --- | --- |
| `worker-plan project` | runs the project check; exit non-zero stops the skill |
| `conventions scan [PATHS] [--base REF] --conventions CHOICE` | numbers the checker findings, merges them into the recorded ones and adds the scope to the record; exit 1 means open findings, not a failure |
| `conventions add --source review --path P --line N --rule NAME --message TEXT --evidence TEXT --severity error\|warning --write TEXT` | records a reviewer finding that holds |
| `conventions report` | prints the record |
| `conventions plan --pick EXPR` | writes `.python-agent-tools/plan.yaml`: slices of related files, each finding with its own path and line |
| `worker-plan check` | validates the plan |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Project check

Run `worker-plan project`. When it exits non-zero, stop and give the user its message. Otherwise keep the check commands it prints and any `missing: KIND` line.

## 2. Scope

Take the scope from the request: `--base REF` for a branch diff, paths for a folder, nothing for the whole project. When the request names none, ask with AskUserQuestion: a branch diff (against the base branch, `main` when the user names none), a path, or the whole project.

## 3. Conventions

Use the `conventions` value only when the request or the stage that called this skill gives it. A `plan.yaml` left by an earlier run does not answer for this run. Otherwise ask with AskUserQuestion, recommended first, one sentence each:

- `plugin-where-silent`: the project's instruction files decide wherever they speak, and this plugin's tasteful-python rules decide where they are silent.
- `project`: only the project's instruction files decide; this plugin's rules are not applied.
- `plugin`: this plugin's tasteful-python rules decide.

Take the contract file from the request, the calling stage or the user, the same way. When none of these names one, Glob `.python-agent-tools/contracts/*.md`; when that finds one, ask whether to judge against it, otherwise the contract is `none`.

## 4. Scan

Run `conventions scan [PATHS] [--base REF] --conventions CHOICE` before the first `add`, so the record knows the scope and which files are tests. Exit 1 only means findings are open. The record keeps what earlier runs judged, so findings outside this scope can show in the report: name them apart. Fixed findings are only counted. When a findings record exists under another conventions choice, `scan` exits 2 and names the recorded one. `--fresh` starts over and drops every recorded judgment, so ask the user before you use it.

## 5. Readers

Dispatch `python-agent-tools:snake-eyes` agents in parallel, one question each, written as `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/reader-questions.md` says. Each question names a few files and asks for facts with `path:line`: what a module holds, which functions and types mix concerns, what a changed behaviour touches and who calls it, and logic repeated across files. Ask for facts, not verdicts. When the scope needs more than about thirty readers, tell the user the count and offer a narrower scope first.

## 6. Review

Dispatch one `python-agent-tools:guido-says` with the scope, the cited facts, the conventions choice and the contract path or `none`. It sends its own snake-eyes readers for facts it still needs, so do not run another reader round for it. Judge what it returns with `${CLAUDE_SKILL_DIR}/references/judging.md`.

## 7. Record and write the report

1. Open the cited line of each finding. Record each one that holds with `conventions add --source review`: `--rule` is the reviewer's rule, `--message` its why, `--evidence` the quoted line, `--write` its fix. Critical and high map to `--severity error`; medium and low to `--severity warning`. Drop the rest and say why in the report.
2. Create `.python-agent-tools/.gitignore` with the single line `*` when it does not exist, then write `.python-agent-tools/reviews/<scope-slug>.md` from `${CLAUDE_SKILL_DIR}/assets/report.template.md`. Use a kebab-case slug of the scope. The report is a draft.
3. Read `${CLAUDE_PLUGIN_ROOT}/skills/agents/check-citations/SKILL.md` and follow it with `path` set to the report, rewriting the report after each correction.
4. Each finding cites at least one line, so when the report has findings, a `check_citations` result with `checked` at 0 read none of them. The report is finished only when `passed` is true and `checked` is not smaller than your count.

## 8. Ask which to fix

Run `conventions report` and show its output unchanged. Then ask with AskUserQuestion, naming the two groups apart: review findings (recorded in step 7) and checker findings (from the scan). Offer: review findings only, checker findings only, numbers or rule names the user types, or none. Warn that `all` picks both groups. When a pick would change a public signature, a dependency or tool config, say so, since its worker will block on it.

## 9. Plan and build

1. When nothing is picked, stop: no plan is written.
2. `conventions plan --pick EXPR` with the user's answer as written.
3. `conventions plan` writes `goal` and the slices, and none of the other keys the recipe requires on entry at build. Read `.python-agent-tools/plan.yaml`, add the keys below, and write the file back with Write:
   - `conventions`: the choice from step 3 of this skill;
   - `check_commands`: the commands `worker-plan project` printed in step 1, each written as `cd 'FOLDER' && COMMAND` when its `project folder:` line names a folder other than the repository root, because workers start at the repository root. When it printed none, leave the key out and tell the user that the plan has no check commands;
   - `stages`: follows the slices, `[build]` for `pip-squeak` slices, `[tests]` for test slices, `[build, tests]` for both;
   - `contract_file`: the contract path, only when there is a contract;
   - `setup_commands`, `repository_tests` and `behavior_commands`: only when the fixes call for them, as the recipe describes.
4. Run `worker-plan check` and fix each problem it names until it passes.
5. Hand the plan to `python-agent-tools:implementation-loop`, which starts at its build stage. Do not dispatch workers from this skill.

## Done when

- the report passed `check_citations` with every citation checked, or it is named as a draft with the citations still failing or unread;
- the picks are asked, and the plan is written and checked, or nothing was picked.
