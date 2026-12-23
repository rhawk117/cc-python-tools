---
description: Weak asserts let a pricing bug through.
tags: [upgrade-tests]
runs: 1
max_turns: 200
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

our tests all pass but a discount bug still made it to production last week. make the suite catch that kind of thing

Everything you'd otherwise ask me: Conventions: plugin-where-silent. I approve the plan as you write it, including the deletions it names, and you may commit on this branch. The scope is src/shop/pricing.py and tests/test_pricing.py. The bug is fixed already and I have no details on it. The suite may grow for this. When you are finished, run `uv run python measure_suite.py > measured.txt`.
