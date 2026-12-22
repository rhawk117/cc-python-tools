# Choosing scenarios by risk

Write tests for the promises whose breakage costs most first. For each promise, name one plausible broken version of the code that the test must reject, before writing the test.

## Where the promises come from

1. The contract file, when the brief or the user names one. It is a Markdown file, normally under `.python-agent-tools/` in the project. Its promises are the list to rank.
2. When no contract file is named, the public signatures, docstrings and callers of the code under test. A caller that relies on a behaviour counts as a promise, because a test that stops that behaviour from changing protects the caller.

A promise the source does not state is not invented. Name it as unknown in the report, so the gap stays visible.

## Ranking

For each promise, write down:

- **Promise:** one claim the public code makes, in the source's own words.
- **Risk:** what a caller or user loses if the promise breaks: data lost or corrupted, a wrong result that looks right, a crash, a permission or money error, or only a cosmetic change.
- **Priority:** `high`, `medium` or `low`. Rank by the size of the loss, then by how many callers depend on the promise, then by how many branches the code path has.

Write the tests in priority order. A `low` promise may be deferred when its reason is written down; a `high` promise is not deferred.

## Plausible broken version

For each ranked promise, name one small change that a careless edit could make and that still runs: an off-by-one bound, a dropped branch, swapped arguments, a lost ordering, a cache that is not invalidated, an exception that is swallowed. The test must fail on that version.

Check the choice before writing the test. When the assertion you have in mind would still pass against the broken version, it does not reject that defect: change the assertion or the scenario. `test-harness mutants` (the measurement step of SKILL.md's Workflow) measures this across a whole module after the tests exist; the broken version named here is the case you state before writing the test. `test-value.md` explains what a survivor means.

## Recording each scenario

```text
Promise: <the claim>
Risk: <what is lost when it breaks>
Priority: high | medium | low
Plausible broken version: <the small change the test rejects>
Test: <the test name, once written>
```

Keep one record per promise. The report lists the records in priority order and the deferred ones with their reasons.
