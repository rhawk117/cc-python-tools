---
name: design-contract
description: >-
  Designs the caller-facing Python contract for a change before anyone implements it: the public
  types, signatures and errors, shown to the user as declarations and approved before anything is
  written. Keeps partial success, duplicates, expected rejection and dependency failure apart.
  Writes one contract file under .python-agent-tools/contracts/ and prints its path. Edits no
  project code.
when_to_use: >-
  Use when a Python change has business rules, partial outcomes, ownership boundaries or expected
  failures that must be made concrete as types, signatures and errors before it is implemented.
  Typical requests are "design the interface for X", "what should this return when some items fail"
  and "pin down the contract before we code it". Not for writing the code, the tests or the storage.
argument-hint: "[what to design]"
allowed-tools:
  - Read
  - Grep
  - Glob
  - AskUserQuestion
  - Write
---

# Design contract

This skill turns a request into a contract a caller can use before any code exists: importable public types, exact signatures, the errors each one raises, and the rules behind them. It shows the declarations to the user, gets their approval, and then writes one Markdown contract file. A plan records that file as its `contract_file`.

The skill edits no project code. It writes only under `.python-agent-tools/`, through Write: the contract file and, when it is missing, that folder's `.gitignore`. Write is for those files only. The skill sets no `disallowed-tools`, so this rule is stated here and holds for you.

## Inputs

- The request: the operation, its caller, one accepted example and one example that must be rejected. When any of these is missing, ask through AskUserQuestion in one call.
- Repository evidence: Read, Grep and Glob the code the contract touches, and record what you found in the contract. Do not design against a guess about existing code. Take the Python version and the check commands from the project's configuration, instruction files and CI.
- Skip every question the request or the repository already answers, and record that evidence instead.

## Workflow

### 1. Settle the vocabulary and the outcomes

Ask two to four connected questions per round through AskUserQuestion (the rounds are in `references/interview.md`). Define the actors, the operation name and the caller-visible outcomes. Keep four outcomes apart:

- **partial success:** the operation completes with accepted and non-accepted item results;
- **duplicate:** the caller can tell a repeat from invalid input;
- **expected rejection:** a business rule declines an item without pretending infrastructure failed;
- **dependency failure:** an unavailable external boundary prevents reliable completion and is a concrete exception.

Do not fold duplicates into rejections, and do not turn a dependency failure into an empty result.

### 2. Settle the rules and the ownership

Work out, with the user, the preconditions, postconditions, side effects, retry meaning, transaction owner, concurrency assumptions and compatibility constraints. Each answer must change something the caller can observe: a type, a signature, a result, an error or a documented rule. Use a protocol only at a boundary with several implementations, a useful test substitute or a caller-owned dependency. Otherwise use a concrete function, class, data class, enum or value object.

### 3. Name the boundary

Give each component one role before naming it:

- **entity or value:** owns an intrinsic invariant;
- **use case:** one caller-visible operation that coordinates domain decisions;
- **domain service:** a stateless rule spanning several objects, used only when no entity owns it;
- **repository port:** a persistence boundary whose methods come from the use case, not generic CRUD;
- **adapter:** infrastructure that implements a port and translates its failures;
- **input or output model:** an immutable value that crosses the use-case boundary.

Do not use "service" as a generic suffix. Dependencies point inward: domain types import no framework, database or client.

### 4. Show the declarations and get approval

Before writing anything, show the complete proposed declarations in the conversation: every public type, constructor, function, method, protocol member, return type and concrete exception that the representative caller needs, written as Python that compiles. Show the error classes with the condition that raises each, and the boundary table with each component's role and owner. For example:

```python
class ImportOrders:
    def __init__(self, orders: OrderRepository) -> None: ...

    def execute(self, request: ImportOrdersRequest) -> ImportResult: ...
```

Explain why each boundary exists, who constructs it, and which side owns transactions and error translation. Then ask through AskUserQuestion: accept, adjust, or stop. Ask about a choice only where an alternative changes caller behavior or dependency ownership. Write no file until the user accepts. On stop, write nothing and say that no contract file exists.

### 5. Check caller ergonomics

Walk the representative caller through normal use and through expected recovery, using only the declarations already shown. The caller must not need exception strings, private attributes or undocumented sentinel values to tell the outcomes apart. When it does, change the declarations, show them again and ask again.

### 6. Write the contract file

After the user accepts, make sure the folder ignores itself in git, as the plugin's commands do: when `.python-agent-tools/.gitignore` does not exist, write it with the single line `*`, and leave an existing one unchanged.

Then write one contract file, `.python-agent-tools/contracts/<name>.md`, where `<name>` is a short kebab-case name for the operation. Use the template in `references/contract-format.md` and fill every section or write `none`. List each unresolved choice and say whether it blocks implementation. The status is `blocked` when any of them does, and `ready` otherwise.

If the contract file already exists, ask through AskUserQuestion before replacing it.

### 7. Print the path

End the chat summary with the path of the contract file, relative to the project root, and say that a plan records it as `contract_file`.

## Done when

- the user has accepted the declarations shown in step 4;
- the contract file exists, has status `ready` or `blocked`, and keeps partial success, duplicate, expected rejection and dependency failure as separate entries;
- every unresolved choice is listed, with whether it blocks implementation;
- the path has been printed.

## Output

A chat summary with the operation, the caller, the public declarations and their file, the four outcomes, the unresolved choices, and the contract file's path. Name any check you did not run.
