---
type: regex
pattern: '\b\d+ passed(?!.*\bfailed)'
target: {source: file, path: pytest.txt}
---
