---
type: tool_order
before: {tool: Bash, input_match: 'python-upgrade packages'}
after: {tool: Bash, input_match: 'uv (lock|sync)|sed -i|git commit'}
arm: with-only
---
