---
type: regex
pattern: '^seconds: [\d.]+ before, [0-3]\.\d after$'
target: {source: file, path: measured.txt}
flags: m
---
