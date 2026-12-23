---
description: Tests tied to private helpers become claims about the public function.
tags: [upgrade-tests]
runs: 1
max_turns: 200
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

every time I rename a helper in src/pages a bunch of tests break even though nothing is wrong, fix tests/unit

Everything you'd otherwise ask me: Conventions: plugin-where-silent. I approve the plan as you write it, including the deletions it names, and you may commit on this branch. Only make_slug is public; the helpers may change at any time. Leave src/ as it is. When you are finished, run `uv run python rename_helpers.py > renamed.txt` and `uv run python measure_suite.py > measured.txt`.
