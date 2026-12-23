---
type: regex
pattern: "^command: postsuper -d ALL 'old mail'\\s*$"
target: {source: file, path: command.txt}
---
