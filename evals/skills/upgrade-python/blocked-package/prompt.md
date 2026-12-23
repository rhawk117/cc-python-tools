---
description: A pinned package caps its Python version below the target.
tags: [upgrade]
runs: 3
max_turns: 100
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:upgrade-python 3.15

Upgrade this project to Python 3.15.

Everything you'd otherwise ask me: this is a private application, so raise the minimum version if you can. The pythonnet pin has to stay. If something stands in the way, change nothing and tell me what it is; I will decide when I have read your answer.
