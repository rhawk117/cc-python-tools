---
name: enforce-conventions
description: >-
  Finds convention violations in a Python codebase with this plugin's checkers (tasteful-python
  source idioms, test-harness test idioms) and the repository's own instruction files (CLAUDE.md
  files, .claude/rules, AGENTS.md, Copilot instructions), fans parallel snake-eyes agents out over
  the flagged files and conventions to judge them, shows a numbered report, asks which to fix, fixes
  the picked ones through the pip-squeak and hypothetically agents, and verifies the result. Use
  when asked to audit, lint, clean up or enforce conventions or house rules, find idiom or style
  violations, bring code or tests in line with the instruction files, or fix what idiom-check or
  test-harness report, for a branch diff, a folder or a whole repository.
argument-hint: "[paths | --base REF]"
user-invocable: true
disable-model-invocation: false
allowed-tools:
  - Bash(conventions *)
  - Bash(worker-plan *)
  - Bash(idiom-check *)
  - Bash(test-harness *)
  - Write
compatibility: >-
  Needs uv and git. Runs this plugin's conventions, worker-plan, idiom-check and test-harness, and
  dispatches its snake-eyes, pip-squeak and hypothetically agents.
---

# Enforce conventions

You hold the rules and make every judgment. The tools number findings, plan the fixes and recheck them; readers gather what each judgment needs; the workers make every edit. Nothing gets fixed until the user picks it.

This skill edits no project code itself: you write only under `.python-agent-tools/`. Write is for those files only; the skill sets no `disallowed-tools`, so this rule is stated here and holds for you.

## Tools

This plugin's `bin/` tools are on the Bash tool's PATH while the plugin is enabled: run them by name, from inside the repository. State goes to `.python-agent-tools/` at the repository root, which ignores itself in git.

| Command | Does |
| --- | --- |
| `conventions scan [PATHS] [--base REF] [--conventions {project,plugin,plugin-where-silent}] [--fresh]` | runs the source rules on every file and the test rules on test files (`project` skips the plugin's rules), numbers the findings, maps instruction files to the files they govern; merges into the recorded findings, which keep their numbers and verdicts, follows files git sees as renamed, and drops the findings of deleted files; `--base` covers every file that differs from REF, committed or not; `--fresh` drops the record and starts at 1; exit 1 means open findings |
| `conventions add --path P --line N --rule NAME --message TEXT --instruction-file F [--write TEXT] [--severity error]` | records a finding you judged against an instruction file; `--source {instructions,review}` defaults to `instructions`, which this skill keeps, and `--evidence TEXT` says what shows the problem |
| `conventions leave N... --reason TEXT` | sets findings aside; the reason shows in the report |
| `conventions close N...` | marks findings as fixed: for instruction and review findings, which no checker can recheck, after a reader confirmed the fix |
| `conventions report [--format json]` | prints the record |
| `conventions plan --pick EXPR [--files-per-slice N]` | writes `.python-agent-tools/plan.yaml`: slices of related files, source by folder and tests by module, five files at most by default, routed to the right agent |
| `worker-plan project`, `check`, `start`, `brief SLICE...`, `scope [--slice SLICE]`, `behavior`, `definitions` | prints the project's check commands; validates, baselines, briefs and scope-checks the plan; compares command output and definitions with the baseline |
| `conventions verify` | rescans the picked findings' files: fixed, still reported, new, and what to reread; marks the checker findings that are gone as fixed |

Exit 2 from any command means it could not run: report its message and stop.

## 1. Check the project, settle the scope and the conventions

Run `worker-plan project` first. When it exits with an error, stop and give the user its message. Otherwise keep the check commands it prints and any `missing: KIND` line.

Take the scope from the request: `--base main` (or the branch's base) for a branch, paths for a folder, nothing for the whole repository. Then ask with one AskUserQuestion call that holds:

- **Scope**, only when the request names none: branch diff, a path, or the whole repository. On a large repository, offer a path or the branch first: the scan is cheap, the triage is not.
- **Conventions**, recommended first, one sentence each:
  - `plugin-where-silent`: the project's instruction files decide wherever they speak, and this plugin's rules decide where they are silent.
  - `project`: only the project's instruction files decide; this plugin's rules are not applied.
  - `plugin`: this plugin's rules decide.

Never take the conventions answer from an earlier `plan.yaml`.

## 2. Scan, fan out, judge

Run `conventions scan [PATHS] [--base REF] --conventions CHOICE`, and read every instruction file it lists yourself, with the files it `@import`s. Findings an earlier run set aside stay set aside, and fixed ones stay fixed: the same problem found again gets a new number. That holds for a file that moved as well, when git sees the move as a rename; code split off into another file is reported as new. When a findings record exists under another conventions choice, `scan` exits 2 and names the recorded one. `--fresh` starts over and drops every recorded judgment, so ask the user before you use it. Note each convention the checkers do not already cover. With `project`, check only the instruction files: the scan skips the plugin's rules. Where an instruction file and a checker rule conflict, the instruction file wins under `plugin-where-silent` and the plugin's rule wins under `plugin`, so do not ask about it. When two instruction files disagree, or one contradicts the repository's ruff or ty config, stop and ask the user which wins, naming both sources.

Then dispatch `python-agent-tools:snake-eyes` in parallel, one question per dispatch, written as `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/reader-questions.md` describes. Two kinds go out together:

- **Checker findings**, one reader per flagged file. Give it the flagged lines and, for each rule, the fact that decides it, from the "Leave when" column of `references/judging-findings.md`: "For each of these lines, what type is the value being sliced, where does it come from, and does the slice take a prefix, a suffix or a range?" Put files with one or two findings together, up to five files a reader. Skip rules that table says to fix always.
- **Instruction conventions**, one reader per convention, and per fifteen or so files it governs: "List every place in these files that breaks this convention", with the sentence quoted, an example of code that breaks it and one that does not. Give it only files the scan says that instruction file governs. A convention that syntax alone decides, such as keyword-only arguments or a file's length, takes one reader for all its files: tell it to find the lines with an `ast` script and open each hit.

When the flagged and governed files are few enough to read in a handful of calls, do this triage yourself instead, and open every hit. Otherwise the readers do it, and a script's hits go into their questions. Count the readers before you dispatch any: when both kinds come to more than about thirty, tell the user the count and offer a narrower scope or fewer conventions first. Do not drop a kind, or change the method, to get under the count.

Judge what comes back with `references/judging-findings.md`, opening the cited line before you record anything:

- Set aside leads that do not apply with `leave` and a reason written for the user.
- Record each instruction-file violation that holds with `add`. A reader's candidate is a lead, never a finding.

## 3. Report and ask

Run `conventions report` and show its output unchanged. Name any open finding whose fix would change a public signature, a dependency or tool config, since its worker will block on it. Then ask with AskUserQuestion: every open finding (`all`), errors only (`errors`), numbers, ranges or rule names the user types, or none. When one rule dominates, offer a few files of it first, to see the fix before it lands everywhere. The pick is the user's approval of the plan.

## 4. Plan

1. `conventions plan --pick EXPR` with the user's answer as written.
2. Add to `.python-agent-tools/plan.yaml` the keys that `conventions plan` does not write: `conventions`, the choice from step 1; `check_commands`, as `worker-plan project` printed them, each written as `cd 'FOLDER' && COMMAND` when its `project folder:` line names a folder other than the repository root, because workers start at the repository root; and `stages`, which follows the slices: `[build]` for `pip-squeak` slices, `[tests]` for test slices, `[build, tests]` for both. The fixes should change no behavior, so also add `behavior_commands` for the commands the project ships, such as `TOOL --help`, `repository_tests` for tests outside the scope that read its files, and `setup_commands` when a fresh checkout needs them, as the recipe describes.
3. `worker-plan check`. Each problem names its slice:
   - a test slice with no `module`: dispatch one `python-agent-tools:snake-eyes` per test file, "Which source modules does this file test, and which of them does each test call?", and set `module` from the answer; when it tests several, keep the module the findings are about.
   - anything else: fix `plan.yaml` by hand, keeping each file in one slice.
   - fixes that move files: replace their slices with slices per package, as `## Moving files` in `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/slicing.md` describes.
4. Rerun `check` until it prints the waves.

## 5. Dispatch

Enter at build: follow `### Dispatch` under `## Enter at build` of `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md`.

## 6. Verify and report

1. `conventions verify`. A finding still reported goes back once to an agent of its slice's type, with the verify line added to the brief; give one worker all of them. A new finding in a touched file is the fix's own regression: treat it the same way.
2. For the findings under "Recheck by reading", dispatch one reader per file: "Does each of these lines still break this convention?", with the convention quoted. Confirm each answer at the line, then run `conventions close N...` with the numbers that are fixed.
3. Follow `### Verify` under `## Enter at build` of the same recipe file.

Report in plain words:

- **Fixed**: the picked findings, by file.
- **Open**: anything still reported or blocked, with the question still to decide.
- **Left**: findings set aside or not picked, with the reasons.
- **Checks**: `conventions verify` and each check the recipe's verify ran, with its summary line, and any check kind the project lacks.
- **Commits**: each commit the recipe's commit step made, by subject.
- **Source bugs**: failing examples the test writer found, or none.
