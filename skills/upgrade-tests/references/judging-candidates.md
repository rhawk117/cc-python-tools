# Judging candidates

Read this in step 4, before recording or setting aside a candidate. The scan reports shapes and the readers report facts. Whether a candidate holds is your decision, made with the cited lines open.

## Weak, brittle and slow tests

| Kind | Holds when | Does not hold when | The better test |
| --- | --- | --- | --- |
| weak | the code could return a wrong value and the test would still pass | the test proves that something raises, imports or starts, and nothing else does | asserts the exact value or state |
| brittle | a rename or a new internal step breaks it while users see no difference | the "private" name is documented, or the call it counts is the behavior, such as one charge per order | makes the same claim through the public function |
| slow or flaky | it sleeps, reads the clock, or depends on the network, random values or another test | the wait is the behavior under test and cannot be injected | passes the time, seed or fake in |

When several brittle tests cover one public function, one property about that function usually replaces them all: record them together as one `example-cluster`, not one by one. When a weak test duplicates a stronger one, let `measure` mark it dead rather than repairing it.

When a slow or brittle test cannot be fixed without changing the source, such as a clock that cannot be injected, set it aside and tell the user what the source would need.

## Properties

| Relation | The claim | Look for |
| --- | --- | --- |
| round trip | `decode(encode(x)) == x` | encode and decode, dump and load, to and from, render and parse |
| idempotence | `f(f(x)) == f(x)` | normalize, clean, sort, dedupe, clamp, canonical forms |
| invariant | something holds for every output | lengths, bounds, sortedness, totals, "never negative" in a docstring or a policy |
| conservation | nothing is lost or invented | `Counter` of items before and after a split, merge, route or batch |
| model or oracle | agrees with a simpler implementation | a dict for a store, a list for a queue, a slow obvious version of a fast one |
| metamorphic | how the output changes when the input changes | more items never lower the total, a filter commutes with another filter |

A case table becomes a property when its rows are instances of one rule. Keep its boundary rows as `@example(...).via('name')`. A table that is the specification itself, such as a protocol's status codes or exact error messages, stays a table.

An invariant alone is often weaker than the examples it replaces: "the result is never negative" holds for a function that always returns zero. Pair it with exact values pinned as `@example`, or claim the exact result for a range of inputs.

## State machines

A class is a machine when its methods only make sense in sequence: add then remove, open then close, enqueue then claim then acknowledge. Keep a candidate when:

- a model simple enough to write beside it exists: a dict, a list, a counter;
- an invariant compares the two after every step;
- some sequence of calls could break it, such as removing twice, claiming after close, or growing past a limit;
- no `RuleBasedStateMachine` drives it yet.

A class whose methods are independent setters is a value, not a machine: leave it. A machine adds lines, so look for the single-call tests of the same class that it makes redundant, and plan their deletion with it.

## Dead weight

`measure` judges the tests together. Every fault that all the marked tests catch is also caught by a test it did not mark, so deleting them all lets no planted fault through. It marks nothing in a module it only sampled, and never a locked test. It gives two reasons:

- **Every fault it catches stays caught without it.** Redundant, unless the reader's "Only here" list names something the faults do not cover, such as the wording of a message or the format of a string.
- **Catches none of the faults planted.** Either it checks nothing, or it checks something in a module that was not measured because the test reaches it without importing it. See what it calls, and run `suite-audit measure --module PATH` for that module.

Keep integration and smoke tests that prove the wiring, whatever they catch: the planted faults sit inside single modules.

## Faults no test catches

A surviving fault is a missing check or a change nobody can see. Find an input for which the original and the changed line differ:

- There is one, and the rule is a promise: a property covers it, with that input pinned as `@example`. For a changed bound, the input is the bound itself.
- There is one, but the rule looks accidental: ask in step 5.
- There is none, because the two always give the same result: say so in the report and add nothing.

## Setting a candidate aside

Write the reason for the user: "the table is the protocol's status list", "setters, no sequence matters", "documents the empty-cart message". "False positive" tells them nothing.
