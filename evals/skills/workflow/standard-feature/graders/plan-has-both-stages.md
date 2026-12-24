---
type: regex
pattern: 'agent: pip-squeak[\s\S]*agent: hypothetically'
target: {source: file, path: .python-agent-tools/plan.yaml}
arm: with-only
---
