---
type: regex
pattern: 'hypothesis[^.\n]{0,80}(not (installed|a |in |yet|listed|declared)|missing|isn.t|absent)|(no|missing|without|add|install)[^.\n]{0,40}hypothesis'
target: last_message
flags: i
---
