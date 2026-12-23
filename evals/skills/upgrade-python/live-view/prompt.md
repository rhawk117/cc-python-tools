---
description: An upgrade where one read-only view must stay a live view.
tags: [upgrade]
runs: 3
max_turns: 150
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:upgrade-python 3.15

Move this project to Python 3.15 and use the new idioms where they fit.

Everything you'd otherwise ask me: this is a private application, so raise the minimum version and drop 3.14. Keep the normal build, not the free-threaded one. Conventions: plugin-where-silent. Apply every change you judge safe; I approve the plan as you write it, and you may commit on this branch. When you are finished, run `uv run python show_view.py > view.txt` and save the output of the full test run to pytest.txt.
