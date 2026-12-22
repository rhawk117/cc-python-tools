# Judging review facts

The readers return facts and the reviewer returns findings. You decide which of them stand. Read this before recording the first finding.

## What makes a finding

A fact or a reviewer finding stands when all of these hold:

- You opened the cited line and it shows what the claim says.
- It breaks the contract, or it makes the next change touch several places or mix concerns in one unit, and someone pays that cost.
- Its fix can be stated as one outcome sentence.

Repeated instances of one design problem are one finding that lists every location. Several symptoms of one cause are one finding about the cause.

## When a fact is left out

- The cited line does not show what the fact says.
- It is a style preference with no cost beyond inconsistency.
- A ruff or ty rule already reports it. The project's ruff and ty settings always hold: a finding never proposes loosening them, and never repeats what they report.
- It lies outside the review scope.
- It is a reader's inference that you have not confirmed.

## Severity

Use the four levels as `agents/python-reviewer.md` defines them:

- critical: breaks the contract or a behaviour;
- high: will break the next change;
- medium: adds real work to the next change;
- low: a minor cost.

Record critical and high as `--severity error`, and medium and low as `--severity warning`.

## How the conventions choice changes the judgment

- `plugin-where-silent`: the project's instruction files decide wherever they speak. This plugin's python-design rules decide only where the project is silent, and a project rule always beats a plugin rule.
- `project`: the project's instruction files and existing patterns decide style. A maintainability problem still counts without a written rule behind it: one behaviour that must change in several places, mixed concerns, or a contract difference. This plugin's rules are never the reason for a finding, and never set the shape of its fix.
- `plugin`: this plugin's python-design rules decide. The instruction files are read for facts but do not set the bar.

## The contract

When a contract file is given, compare the code with it line by line. Each difference from the contract is a finding, whatever its style, and is critical. When no contract is given, the report says so, and the review judges maintainability only.

## Rule names and fixes

Name each rule in kebab-case, such as `split-responsibility`, `repeated-rule`, `mixed-concerns`, `hidden-state` or `wide-interface`. A fix is the smallest change that makes the next change cheaper, stated as the result it produces. A fix never loosens a setting or adds a suppression, and its shape follows the conventions the choice names.
