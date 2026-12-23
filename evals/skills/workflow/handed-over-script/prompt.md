---
description: A repeated chore that belongs to automate-task, not to the code pipeline.
tags: [smoke]
runs: 1
max_turns: 100
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:workflow every night I move logs older than 30 days from logs/ to the archive/ folder, automate it

Everything you'd otherwise ask me: age is the file's modification time, only files ending in .log directly in logs/, keep the file name, and skip and report a file that already exists in archive/. A dry run flag lists the moves without making them. Exit 0 when everything moved, 1 when a file was skipped, 2 when a folder is missing. Standard library only. The script goes in this folder. I run it from cron at 02:00 and will install that myself. I accept the brief as you write it.
