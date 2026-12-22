# Contract file format

Write the contract file with this template after the user has accepted the declarations. It is a design record that a plan points to through `contract_file`. Keep the section headings and the field names, and write `none` where a field does not apply.

````markdown
# Contract: <operation>

- **Status:** ready
- **Operation:** `<domain operation>`
- **Caller:** `<consumer>`
- **Vocabulary:** `<term: meaning pairs>`
- **Public artifacts:** `<path and exported symbol>`

## Boundaries

For each component, record:

- **Component:** `<name>`
- **Role:** `entity | value | use-case | domain-service | repository | adapter | DTO`
- **Responsibility:** `<one responsibility>`
- **Owns:** `<state, transaction, resource, or none>`
- **Depends on:** `<inward dependencies>`
- **Public operations:** `<exact signatures>`
- **Failure translation:** `<source error to public error>`

## Declarations and rules

- **Exact declarations:** `<complete importable Python declarations>`
- **Rule ID:** `<R1>`
- **Precondition:** `<condition>`
- **Postcondition:** `<observable result>`
- **Side effects:** `<effects or none>`

## Outcomes and ownership

Keep these four apart. Do not reuse one representation for two of them.

- **Partial success:** `<aggregate representation, with the accepted and non-accepted items>`
- **Duplicate:** `<item or operation representation, distinct from rejection>`
- **Expected rejection:** `<typed result or concrete exception, with the rule that declines it>`
- **Dependency failure:** `<concrete exception, the failed operation, and retry semantics>`
- **Dependency owner:** `<constructor or call owner>`
- **Transaction owner:** `<owner and boundary>`
- **Mutable-state owner:** `<owner and lifetime>`

## Checks

- **Check commands:** `<the project's commands that prove the contract, in the order to run them>`
- **Contract tests:** `<path and promise covered>`

## Examples and evidence

- **Normal:** `<caller example>`
- **Recovery:** `<expected recovery example>`
- **Interface shown to user:** `true | false`
- **Consequential choices accepted:** `true | false`
- **Unresolved:** `<choice and whether it blocks implementation, or none>`
````

## Worked example: batch import

The import result carries one outcome per input item, identified by `input_index` and `order_id`, with a kind of accepted, duplicate or rejected. `partial_success` is true only when accepted items sit alongside duplicate or rejected items. Repository unavailability raises `DependencyFailureError` with the failed operation and whether a retry is safe. It is not an item rejection.

A repository protocol is justified because persistence is owned by the caller and the tests need a meaningful in-memory substitute. `ImportOrders` is an application use case: it owns one operation and receives the repository through its constructor. It is not a generic service or a persistence adapter.

Filled in, the declarations section reads:

```python
@dataclass(frozen=True, slots=True)
class ImportOrdersRequest:
    orders: Sequence[OrderDraft]


@dataclass(frozen=True, slots=True)
class ItemOutcome:
    input_index: int
    order_id: str
    kind: ItemOutcomeKind


class ImportOrders:
    def __init__(self, repository: OrderRepository) -> None: ...

    def execute(self, request: ImportOrdersRequest) -> ImportResult: ...
```
