---
description: A target newer than the last version the bundled catalog covers.
tags: [upgrade]
runs: 3
max_turns: 180
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:upgrade-python 3.16

Take this project from 3.15 to 3.16.

Everything you'd otherwise ask me: I know 3.16 is a pre-release, go ahead with it. This is a private application, so raise the minimum version and drop the older ones. Keep the normal build, not the free-threaded one. Conventions: plugin-where-silent. Use the standard library for replacements, with no new packages. Apply every change you judge safe; I approve the plan as you write it, and you may commit on this branch. When you are finished, run `uv run python show_mask.py > masked.txt` and save the output of the full test run to pytest.txt.
