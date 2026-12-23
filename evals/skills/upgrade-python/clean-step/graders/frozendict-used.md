---
type: regex
pattern: 'RATES[^=]*= frozendict\([\s\S]*SURCHARGES[^=]*= frozendict\('
target: {source: file, path: src/shipping/rates.py}
---
