# Fixtures and strategies sheet

## Built-in fixtures

Hypothesis fails its `function_scoped_fixture` health check when a `@given` test takes a function-scoped fixture, because one fixture value serves every example. The last column is what a property uses instead.

| Fixture            | Scope    | Use it for                                                                               | Inside `@given`                                                      |
| ------------------ | -------- | ---------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `tmp_path`         | function | a scratch folder for one test                                                            | `tmp_path_factory.mktemp('name')` per example                        |
| `tmp_path_factory` | session  | scratch folders on demand, and for session fixtures                                      | as is                                                                |
| `capsys`           | function | text written to `sys.stdout` and `sys.stderr`: `capsys.readouterr().out`                 | `contextlib.redirect_stdout(io.StringIO())`                          |
| `capfd`            | function | output written at the file-descriptor level (`os.write`, C extensions, child processes)  | keep the test example-based                                          |
| `caplog`           | function | log records: `with caplog.at_level(logging.INFO, logger='app'):`, then `caplog.messages` | keep the test example-based                                          |
| `monkeypatch`      | function | process state the code reads directly, through a side-effect fixture                     | the testkit context manager, built on `pytest.MonkeyPatch.context()` |
| `recwarn`          | function | every warning a block raised                                                             | `pytest.warns(Category, match=...)`, which works anywhere            |
| `subtests`         | function | one result per member of a fixed set, inside one test (pytest 9 and later)               | keep the test example-based                                          |
| `pytestconfig`     | session  | `pytestconfig.rootpath` and command-line options                                         | as is                                                                |

A fixture applied with `@pytest.mark.usefixtures` to a `@given` test runs once for all examples, and the health check does not see it. That is right only when its state is the same for every example.

A fixture with `class`, `module`, `package` or `session` scope is a module-level function or lives in a `conftest.py`. Written as a method of a test class, it is deprecated since pytest 9.1 and removed in pytest 10.

## Choosing a strategy

Pick the cheapest row that keeps every generated value valid.

| Input                                           | Strategy                                                                                  |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------- |
| a dataclass whose fields are independent        | `st.from_type(T)` or `st.builds(T)`; `Annotated[int, Ge(1), Le(500)]` bounds are honoured |
| a domain type such as a `NewType` id or code    | `st.register_type_strategy(T, strategy)` once, in a testkit plugin                        |
| one field narrower than its type                | `st.builds(T, field=strategy)`                                                            |
| text with a format                              | `st.from_regex(r'[A-Z]{3}-[0-9]{4}', fullmatch=True)`, with ASCII classes spelled out     |
| fields that constrain each other                | `@st.composite`, drawing the dependent field from the first                               |
| a scenario of related values                    | a frozen dataclass built by one `@st.composite`                                           |
| an existing item of a generated collection      | `st.sampled_from(generated)` inside the composite                                         |
| two arguments sharing one value                 | `st.shared(strategy, key='name')`, with `.flatmap(named_function)` for dependants         |
| a nested structure (tree, document)             | `st.recursive(base, named_extend, max_leaves=...)`                                        |
| a value drawn after the test computed something | `st.data()` with `data.draw(strategy, label='name')`                                      |
| an exact input-output table                     | `st.sampled_from(tuple_of_frozen_cases)`; Hypothesis runs each case once and stops        |
| floats                                          | `st.floats(allow_nan=False, allow_infinity=False)` unless the code must handle them       |
| datetimes                                       | `st.datetimes(timezones=st.just(UTC))`                                                    |

## Sampling

| Shape                                 | Strategy                                                     |
| ------------------------------------- | ------------------------------------------------------------ |
| one member of a collection or enum    | `st.sampled_from(Kind)`, `st.sampled_from(PRODUCTION_TUPLE)` |
| a subset                              | `st.frozensets(st.sampled_from(Kind), min_size=1)`           |
| distinct members in a generated order | `st.lists(st.sampled_from(Kind), unique=True)`               |
| a reordering of a drawn value         | `st.permutations(items)`                                     |
| a member of a computed value          | `data.draw(st.sampled_from(computed), label='picked')`       |
| a list without duplicate keys         | `st.lists(strategy, unique_by=attrgetter('key'))`            |

`st.sampled_from` over a `set` raises `InvalidArgument`; pass a tuple, or `sorted(...)`.
