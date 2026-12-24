---
description: A one-module bug fix at the Light depth, edited by Claude.
tags: [smoke]
runs: 1
max_turns: 80
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:workflow parse_range drops the last page when the range is open-ended ("3-" on a 5-page document gives 3 and 4), fix it

Everything you'd otherwise ask me: Light depth, and you make the edit yourself. Conventions: plugin-where-silent. An open-ended range runs through the last page, and nothing else changes. When you are finished, run `uv run python show_ranges.py > result.txt`.
