---
name: automate-task
description: >-
  Turns a task the user repeats into one Python script that is checked before anyone relies on it.
  Agrees a brief with the user (inputs, outputs, side effects, dry run, exit codes, packages,
  schedule), writes it as a contract file, then enters the implementation-loop recipe at build with
  the script checker among the check commands. Works in a uv project and in a folder with no
  project, where the script declares its own dependencies.
when_to_use: >-
  Use when the user wants a script for a task they do by hand or repeat: a data clean-up, file
  moves, a system check, an API pull, a CI or release step, a cloud inventory, or anything to run on
  a schedule. Not for changing an existing project's code (use implementation-loop) and not for a
  one-off command.
argument-hint: "[task description]"
allowed-tools:
  - Bash(worker-plan *)
  - Bash(uv run ${CLAUDE_SKILL_DIR}/scripts/check_script.py *)
  - Read
  - Grep
  - Glob
  - AskUserQuestion
  - Write
---

# Automate a task

This skill turns a repeated task into one script that declares its own dependencies in a PEP 723 block, so it runs with `uv run` in a uv project and in a folder with no project. The skill sets no tool restriction of its own, so its limit is stated here: it writes only the contract file, the `.gitignore` beside it and the plan file. The build stage writes only the script and the files that belong to it.

## 1. Restate the request

Say the task in two or three sentences, with every technical choice the user has already made: a format, a library, a host, a schedule. Keep each one. Do not ask about them again.

## 2. Check for a project

Run `worker-plan project`. It prints `git repository: yes` or `git repository: no`, whether or not it finds a uv project.

- Exit 0: a uv project, in the folder named on the `project folder:` line. The check commands it prints run in that folder, and join the plan in step 6.
- Any other exit: no uv project here. Say so in one line and go on. The script declares its own Python version and dependencies, so the recipe's project stop is skipped; uv is still needed to run the script.
- `git repository: no`, with either exit: the folder is not a git repository, and step 6 takes its no-git path.

## 3. Choose the kind of task

Read `references/domains.md` and pick the kind the request fits: data, files, system administration, network and HTTP APIs, CI and release, or cloud. A request that spans two kinds takes both sections' questions. The pick is confirmed in step 4, in the same dialog as the open choices.

## 4. Ask once

Make one AskUserQuestion call with at most four questions: the open choices whose answer changes the script most, recommended option first, one sentence each. Give every other open choice the recommended answer and list it in the brief of step 5 as an assumption, which the user can change there. The choices:

- the kind confirmed from step 3;
- inputs and where they come from;
- outputs and their format;
- side effects: what it writes, moves, deletes or sends;
- dry run: which actions it reports without doing;
- exit codes: which failures are partial and which are fatal (`references/script-design.md`);
- packages: offered as options, with the standard library first when it does the job;
- schedule: none, cron, or a systemd timer;
- where the script goes;
- in a uv project, the conventions choice, with the three meanings in `${CLAUDE_PLUGIN_ROOT}/skills/review-python/SKILL.md` section 3. With no project, record `plugin` and say so instead of asking.

In a uv project the conventions choice is always one of the four questions.

## 5. Show the brief and write the contract

Show the agreed brief and wait for the user to accept it. Do not write the contract before that; if the user changes a choice, ask again only about that choice.

When it is accepted, write `.python-agent-tools/contracts/<script-name>.md` with status `ready`. Follow the headings of `${CLAUDE_PLUGIN_ROOT}/skills/design-contract/references/contract-format.md` that fit a script, and put the script's facts under them:

- Boundaries: the operation, where it runs and its packages.
- Declarations and rules: inputs, the command line, outputs, side effects and the dry run.
- Outcomes and ownership: each outcome with its exit code, and who acts on a failure.
- Checks: the check commands.
- Examples and evidence: a normal and a recovery example, then a last line `- **Unresolved:** none`, the format's own name for open choices. Write `none` for any field that does not apply.

If `.python-agent-tools/.gitignore` does not exist, create it with one line, `*`, so the contract and plan folder stays out of git.

## 6. Enter the recipe at build

When step 2 printed `git repository: yes`, write `.python-agent-tools/plan.yaml` with:

- `goal`, one sentence;
- `conventions`, the choice from step 4 (`plugin` when there is no project);
- one `pip-squeak` slice whose files are the script and the files that belong to it;
- `contract_file` set to the contract path;
- `stages: [contract, build]`, plus `review` when the user wants a review and there is a uv project;
- `reuse` naming the template, `${CLAUDE_SKILL_DIR}/assets/script.template.py`;
- `check_commands`: `uv run ${CLAUDE_SKILL_DIR}/scripts/check_script.py SCRIPT` and `uv run SCRIPT --help`, plus, in a uv project, the commands `worker-plan project` printed, each written as `cd 'FOLDER' && COMMAND` with the folder from its `project folder:` line.

A brief does not expand `${CLAUDE_SKILL_DIR}`. Write the absolute path of this skill's folder in place of the variable in every plan command and in `reuse`.

Run `worker-plan check`, fix every problem it reports, and show the user the slice's files and its done check. The brief accepted in step 5 is the approval of this one-slice plan. Then follow `${CLAUDE_PLUGIN_ROOT}/skills/agents/implementation-loop/references/recipe.md` from `## Enter at build`. The contract stage is already done, so the recipe starts at build.

**No git repository.** When step 2 printed `git repository: no`, the other `worker-plan` commands cannot run: each exits 2 with `PATH is not inside a git repository`. Write no plan and run no `worker-plan` command. `pip-squeak` works in a git worktree, so it cannot start here: use one `general-purpose` agent instead. Tell it to read `${CLAUDE_PLUGIN_ROOT}/skills/agents/tasteful-python/SKILL.md` first, to edit only the files of its brief, and to report each check command with its result. Its brief is written by hand, with these lines: `Goal:`, `Files:`, `Conventions:` (always `plugin` here), `Check commands:` (the two script commands with the absolute path), `Contract file:`, `Behavior:` and `Done when:`. Then run the check commands yourself. Never run `git init` for the user; say the folder is not a repository and the plan was skipped.

## 7. Run and report

- Run `uv run SCRIPT --help` to confirm the command line matches the contract.
- Run the dry run only when it touches nothing but local files. Otherwise say it was skipped and why.
- Read the checker's verdict. Exit 0 means every check passed. Exit 1 means a check failed: name it and send it back to the same agent once. Exit 2 means the script could not be read. Exit 3 means ruff or ty could not run: rerun the checker once, and if it still exits 3, report that and do not call the script verified.
- The schedule is recorded in the contract. Installing it is outside this skill, and the skill does not write it.

Report the script path, the contract path, the plan path when one was written, the checker's verdict line, the dry run result or why it was skipped, and any choice still open.
