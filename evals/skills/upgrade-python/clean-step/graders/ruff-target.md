---
type: regex
pattern: 'py314|Python :: 3\.14'
match: not_contains
target: {source: file, path: pyproject.toml}
---
