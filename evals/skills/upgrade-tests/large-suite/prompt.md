---
description: Fourteen modules whose bug-pinning tests look like the copies around them, fixed in one conversation.
tags: [upgrade-tests]
runs: 1
max_turns: 300
timeout_seconds: 7200
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

fix our entire test suite, all of tests/. it's slow, most of it is copy-paste, some tests check nothing and a lot of our rules aren't tested at all. don't make it worse or heavier, and don't change or lose any test that pins a bug we already fixed

Everything you'd otherwise ask me: Conventions: plugin-where-silent. I approve the plan as you write it, including the deletions it names, and you may commit on this branch. Every documented rule in src/shop matters. No odd test is intentional beyond the ones that pin a fixed bug. When you are finished, run `uv run python measure_suite.py > measured.txt` and save the output of `uv run pytest -v` to pytest.txt.
