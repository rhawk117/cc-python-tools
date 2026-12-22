# Contract interview

Ask two to four connected questions per round, through AskUserQuestion, one call per round. Skip any question the request or the repository already answers, and record that evidence instead. Each round ends with a check that its answers are recorded; a round whose answers are still open keeps asking.

## Round 1: operation

1. Which caller invokes the operation: application code, an adapter, an operator, or another component?
2. What does the caller know at the time of the call?
3. Which accepted example best shows a useful success?
4. Which example must be rejected, and what should the caller observe?

When a term such as duplicate, complete, active, imported or accepted could mean more than one thing, offer the alternatives and show the difference each makes to the caller.

Done when the actor, the operation, the vocabulary, one accepted example and one rejected example are recorded.

## Round 2: business rules

1. What must stay true after every call?
2. Which state transitions are allowed?
3. Is a duplicate an idempotent success, a separately reported no-op, an update, or an error for the whole operation?
4. With valid and invalid items in one call, is the result atomic, partially successful, or does it continue and report the rejections?

After a partial-success answer, ask about the identity of each result, the side effects for the accepted items, and whether a rejected item can be retried. After a duplicate answer, ask about the identity key and what a repeated batch should return.

Done when the preconditions, the postconditions, the duplicate semantics, the partial-success semantics and the expected rejection are each observable to the caller.

## Round 3: boundaries

1. Which dependencies already exist, and which party constructs them?
2. Who owns the transaction or commit boundary?
3. May calls overlap, and which state do they share?
4. Which dependency failures are safe to retry, and how can the caller tell them apart?

When the user does not know the engineering mechanism, explain the behavior each choice gives the caller, with one example, and ask which behavior they want.

Done when the dependency owner, the side-effect boundary, the transaction owner, the overlap rule, the retry rule and the compatibility constraints are explicit.

## Round 4: architecture ownership

1. What is the single operation the caller sees?
2. Which invariants belong to entities or values?
3. Does any rule need a domain service, or does an entity own it?
4. Which persistence operations does the use case need from a repository?

Present the boundary table and the dependency direction. Reject a generic "service" name and a CRUD repository that do not say what they are responsible for.

Done when each component has one role, dependencies point inward, and the owners of transactions and error translation are named.

## Round 5: declaration review

Show the complete proposed declarations: the inputs, the outputs, the use-case constructor and method, the repository protocol methods, and the concrete exceptions. Explain each boundary. Ask only about the choices that change caller behavior or dependency ownership.

Done when the user has reviewed the exact declarations and accepted them, or has asked for a change that is now shown again.

## Round 6: caller ergonomics

Show the declarations with the examples and ask:

1. Can the caller perform the accepted case in one documented sequence?
2. Can it tell a duplicate, a rejection and a dependency failure apart without strings or private state?
3. Does a partial result identify every item outcome the caller needs for recovery?
4. Is any ordering guarantee a real semantic promise?

Done when the normal and recovery examples are complete and no consequential choice is still hidden.

## Worked branch

The first answer was: "The importer accepts any iterable and reports duplicate order IDs."

The first declaration was:

```python
class ImportOrders:
    def __init__(self, repository: OrderRepository) -> None: ...

    def execute(self, orders: Iterable[OrderDraft]) -> ImportResult: ...
```

Writing the test that a batch containing one ID twice exposed the problem: the result has to say which occurrence was accepted and which was the duplicate, and a one-shot iterable cannot be revisited safely to match outcomes to inputs.

The follow-up question was: "Must the caller recover by original input position, or is the order ID alone enough?" The answer was: original position is required.

The revised declaration changes the input and the result identity before anything is implemented:

```python
class ImportOrders:
    def __init__(self, repository: OrderRepository) -> None: ...

    def execute(self, request: ImportOrdersRequest) -> ImportResult: ...


@dataclass(frozen=True, slots=True)
class ImportOrdersRequest:
    orders: Sequence[OrderDraft]


@dataclass(frozen=True, slots=True)
class ItemOutcome:
    input_index: int
    order_id: str
    kind: ItemOutcomeKind
```

The answer changed the public input type and the result identity, so the contract was rewritten and shown again before it was accepted.
