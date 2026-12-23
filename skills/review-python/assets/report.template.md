# Review: {{SCOPE}}

Status: {{draft | finished}}, finished only when `check_citations` passes this report.

## Scope

- Scope: {{branch BRANCH against BASE | paths PATHS | whole project}}
- Conventions: {{plugin-where-silent | project | plugin}}
- Contract file: {{path of the contract file, or none}}

## Summary

{{A short paragraph: the overall shape of the scope, the most consequential findings, and what is in good shape. Plain words.}}

## Findings

- `{{path.py:line}}` `{{the quoted line, copied exactly}}`
  - Rule: {{kebab-case rule name}}
  - Severity: {{critical | high | medium | low}}
  - Why: {{why it breaks the contract or costs the next change, with only the reasoning the reader needs to act on it}}
  - Fix: {{one outcome sentence}}

Repeat the item for each location of a finding. When no finding holds, write "No actionable finding in this scope." in place of the list.

## Not reviewed

- {{path or area, and why it was left out, or "nothing"}}

## Count

{{N}} findings: {{N}} critical, {{N}} high, {{N}} medium, {{N}} low. {{A contract was given | No contract was given; maintainability only}}.
