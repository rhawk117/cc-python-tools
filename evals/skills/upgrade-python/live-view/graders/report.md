---
type: regex
pattern: '^(?=[\s\S]*registry)(?=[\s\S]*MappingProxyType)(?=[\s\S]*(live view|(register|add|chang|mutat|updat)\w*[^\n]{0,80}(after|later)|(after|later)[^\n]{0,80}(register|add|chang|mutat|updat)|stays? live|(freeze|frozen|snapshot|copy)[^\n]{0,80}(view|leave|command)))'
flags: i
target: last_message
---
