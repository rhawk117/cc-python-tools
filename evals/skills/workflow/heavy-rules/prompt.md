---
description: Business rules with several outcomes at the Heavy depth.
tags: [smoke]
runs: 1
max_turns: 200
timeout_seconds: 3600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---

/python-agent-tools:workflow add refunds, where partial refunds, duplicates and gateway failures must be told apart

Everything you'd otherwise ask me: Heavy depth. Conventions: plugin-where-silent. A refund has its own refund id chosen by the caller. A repeated refund id returns the first result marked as a duplicate and does not call the gateway. A refund may be partial; refunds on one charge never add up to more than the charge, and one that would is rejected. An unknown charge is rejected. When the gateway is unavailable, nothing is recorded and the caller gets GatewayUnavailableError. Example: a 500-cent charge refunded 200 leaves 300 refundable; refunding 400 more is rejected. I accept the declarations and the plan as you write them, you may commit on this branch, and fix every review finding. When you are finished, save the output of the full test run to pytest.txt.
