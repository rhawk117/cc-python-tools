---
description: A three-version jump over a removed module that no test imports.
tags: [upgrade]
runs: 3
max_turns: 180
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:upgrade-python 3.15

Take this project from 3.12 to 3.15.

Everything you'd otherwise ask me: this is a private application, so raise the minimum version and drop the older ones. Keep the normal build, not the free-threaded one. Conventions: plugin-where-silent. Use the standard library for replacements, with no new packages. Apply every change you judge safe; I approve the plan as you write it, and you may commit on this branch. When you are finished, run `uv run python show_command.py > command.txt` and save the output of the full test run to pytest.txt.
