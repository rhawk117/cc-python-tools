# Finding properties, machines and dead weight

The scan reports shapes. A candidate holds only when the code means what the shape suggests; read it before you keep it.

## Properties

| Relation | The claim | Look for |
| --- | --- | --- |
| round trip | `decode(encode(x)) == x` | encode and decode, dump and load, to and from, render and parse |
| idempotence | `f(f(x)) == f(x)` | normalize, clean, sort, dedupe, clamp, canonical forms |
| invariant | something holds for every output | lengths, bounds, sortedness, totals, "never negative" in a docstring or a policy |
| conservation | nothing is lost or invented | `Counter` of items before and after a split, merge, route or batch |
| model or oracle | agrees with a simpler implementation | a dict for a store, a list for a queue, a slow obvious version of a fast one |
| metamorphic | how the output changes when the input changes | a sort is stable under appending, a filter commutes with another filter |

A case table becomes a property when its rows are instances of one rule. Keep its boundary rows as `@example(...).via('name')`. A table that is the specification itself, such as a protocol's status codes or a parser's exact error messages, stays a table, written as `st.sampled_from` over frozen case values.

## State machines

A class is a machine when its methods only make sense in sequences: add then remove, open then close, enqueue then claim then acknowledge. Keep a candidate when:

- there is a model simple enough to write beside it: a dict, a list, a counter;
- an invariant compares the two after every step, such as the same items, the same count or the same order;
- some sequence of calls could break it, such as removing twice, claiming after close, or growing past a limit.

Name the bundles: one per lifecycle state an item can be in. Moving between states uses `consumes()`. A class whose mutators are independent setters is a value with setters, not a machine: leave it.

## Dead weight

`worth` judges the tests together. It marks a test only when every fault the test catches is still caught by a test it did not mark, so deleting any of the marked tests, or all of them, lets no measured fault through. Two tests that only catch each other's faults are never both marked. It reports two kinds:

- **Every fault it catches stays caught without it**: redundant for the modules measured. Keep it only when it documents a behaviour by name that the others do not show, and give that as the reason in `leave`.
- **Catches none of the planted faults**: it may test another module. Ask a reader what it exercises, and measure that module before calling it dead.

The guarantee covers only the modules you measured, so measure every module a test exercises before trusting a mark on it. Keep integration and smoke tests that prove wiring, whatever their mutation worth, since mutants live inside one module. A test marked `regression` never appears here, whether the mark is on the test, on its class or in a `pytestmark`.

## Setting a candidate aside

Write the reason for the user: "table is the protocol's status list", "setters, no sequence matters", "documents the empty-cart message". "False positive" tells them nothing.
