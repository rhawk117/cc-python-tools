---
description: A feature across three modules at the Standard depth.
tags: [smoke]
runs: 1
max_turns: 200
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:workflow retry failed uploads up to three times and tell the caller which ones gave up

Everything you'd otherwise ask me: Standard depth. Conventions: plugin-where-silent. Three attempts in total per file, no waiting between them. Only UploadFailedError is retried. A file that gives up does not stop the rest. send_all returns the stored files and the ones that gave up, and describe_batch names the ones that gave up. Changing both signatures is fine. I approve the plan as you write it, and you may commit on this branch. When you are finished, save the output of the full test run to pytest.txt.
