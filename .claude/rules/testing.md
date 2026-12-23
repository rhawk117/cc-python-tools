---
paths:
  - '**/tests/**/*.py'
  - '**/test_*.py'
  - '**/conftest.py'
---

# Python tests

These rules add to the Python rules, which still apply in full. Tests are Hypothesis-first: the `property-based-testing` skill (`skills/agents/property-based-testing/SKILL.md`) holds the full doctrine, its references hold the patterns, and `make harness.check` checks the suite against its rules. This file says how this repository applies it.

## Shape

- Test behavior, not the current code. Arrangement lives in fixtures, never in the test body, so the code under test can change without rewriting the test.
- A fixture lives in the narrowest scope that uses it: inside the test class when only that class needs it, at module level when several classes in one file do, in the nearest `conftest.py` beyond that.
- A value or strategy that a fixture or a test reads sits as an immutable class attribute; the situation computed from it (collaborators, a harness) is a fixture.
- Bundle collaborators into a frozen dataclass fixture. Use `@pytest.mark.usefixtures` for fixtures the body never references.
- Fake repositories over mocks. `monkeypatch` is a last resort for process state the code reads directly; inject the value instead, since `monkeypatch.chdir()` means the code should take a root path.
- No side effects, no races, no inline imports of the code under test.
- Builders, harnesses, suites and fakes are files in `packages/<pkg>/src/<import name>/testing/`, imported by their real name, from the same package or another one (`test_harness.testing.repositories`). Nothing imports from a package's `tests/`, and runtime code never imports `testing`. A `conftest.py` holds fixtures only.

## Tiers

- A package's tests live in `packages/<pkg>/tests/<concept>/{unit,integration,smoke}/`. `packages/docs` and `packages/facts` also have an `e2e` tier. The directory sets the tier. The root `conftest.py` marks each test from its directory, and a test module under any of these trees outside a tier directory fails collection. Never write a tier mark by hand under these trees. The plugin and repository tests in the root `tests/` keep explicit tier marks until they adopt this layout.
- `unit` tests use fakes and memory. `integration` tests touch a database, real git, a child process or the filesystem. `smoke` tests run an entry point through real resources.

## Helpers

- A repeated act-and-assert becomes a helper method on the class, named for the outcome it proves, so each test body reads as one scenario and one expectation.
- A helper takes the scenario and the harness as arguments; building collaborators stays in fixtures or in a module-level factory the fixtures and helpers share.
- A helper that only acts is named for what it returns and leaves the assert to the test (`find_storage_issue` below).
- An assertion several modules make becomes `assert_<claim>` in `packages/<pkg>/src/<import name>/testing/`. Never set `__tracebackhide__`, which leaves the line that failed out of the traceback. The root `conftest.py` registers that package with `pytest.register_assert_rewrite`, and `.property-tests.yaml` lists it under `testkit_packages`.

```python
@dataclass(slots=True, kw_only=True, frozen=True)
class UploadHarness:
    storage: MemoryUploadStorage
    service: UploadService


def create_harness(storage: MemoryUploadStorage) -> UploadHarness:
    return UploadHarness(storage=storage, service=UploadService(storage=storage))


class TestStoreUpload:
    photo = Upload(filename='photo.png', size=2_048)
    invalid_uploads = st.one_of(
        st.builds(Upload, filename=st.just('blank.png'), size=st.just(0)),
        st.builds(Upload, filename=st.just('scan.png'), size=st.integers(min_value=10_000_001)),
    )

    @pytest.fixture
    def stocked_harness(self) -> UploadHarness:
        return create_harness(MemoryUploadStorage(uploads={self.photo.filename: self.photo}))

    def assert_rejected_without_change(self, harness: UploadHarness, upload: Upload) -> None:
        stored_before = len(harness.storage)
        with pytest.raises(VaultError):
            harness.service.store(upload)
        assert len(harness.storage) == stored_before

    @given(upload=invalid_uploads)
    def test_invalid_upload_is_rejected(self, *, upload: Upload) -> None:
        self.assert_rejected_without_change(create_harness(MemoryUploadStorage()), upload)

    def test_duplicate_upload_is_rejected(self, stocked_harness: UploadHarness) -> None:
        self.assert_rejected_without_change(stocked_harness, self.photo)
```

## Hypothesis first

- A claim that holds for every value of a kind is a property: `@given` over a strategy. Strategies sit as class attributes beside the test, built from the domain types with `st.builds`. Generate valid values directly; a `.filter()` or `assume()` that rejects most draws fails `filter_too_much`.
- New tests use no `pytest.mark.parametrize`, `pytest.param` or fixture `params=`:
  - a named boundary a reader should see (`empty`, `at-limit`, `one-over-limit`) is pinned on the property with `@example(...).via('name')`;
  - an exact input-output table becomes `st.sampled_from` over frozen case dataclasses;
  - an implementation matrix becomes a contract suite (see Suites).
- The suite still carries parametrize cases functions and Scenario classes. They migrate to properties in their own changes; until then `.property-tests.yaml` sets `no-parametrize` to warning. Never add a new one.
- A test about an existing item draws it from what the strategy generated (`st.sampled_from(stored)`); fresh values almost never collide.
- State a relation the code must keep: a round trip, idempotence, conservation (`collections.Counter` before and after), agreement with a model, or an independent oracle. Computing the expected value with the code's own algorithm, or comparing a value with itself, proves nothing.
- `@given` arguments are keyword-only, after `*` in the signature.
- `@given` tests take no function-scoped fixtures, built-ins included (`tmp_path`, `capsys`, `caplog`, `monkeypatch`): Hypothesis reuses them across examples and fails its `function_scoped_fixture` health check. Build per-example state in a helper method, or take a session-scoped fixture such as `tmp_path_factory`.
- `@given` is allowed in every tier, suites included. An integration property opens a fresh backend per example, from `tmp_path_factory` or a helper context manager.
- A regression is pinned with `@example(...).via('regression: what broke')` on the property that covers it, and that test is marked `@pytest.mark.regression`. When no property covers it yet, write the property first.
- Run budgets live in the `dev`, `ci`, `thorough` and `nightly` profiles the root `conftest.py` registers; `nightly` is for `.github/workflows/nightly.yml`. A test sets `settings` only to suppress a health check it has a reason for, and never sets `max_examples`.
- An orchestrator (queue, dispatcher, ledger) gets a `RuleBasedStateMachine` that drives the object and a plain model side by side, with an `@invariant()` comparing them.

```python
@dataclass(slots=True, kw_only=True, frozen=True)
class SuffixCase:
    filename: str
    suffix: str


class TestUploadPolicy:
    options = UploadOptions(max_bytes=100)
    allowed_uploads = st.builds(
        Upload,
        filename=st.sampled_from(('photo.png', 'scan.jpg')),
        size=st.integers(min_value=1, max_value=100),
    )
    oversized_uploads = st.builds(
        Upload,
        filename=st.just('scan.png'),
        size=st.integers(min_value=101),
    )
    suffix_cases = st.sampled_from((
        SuffixCase(filename='scan.PNG', suffix='.png'),
        SuffixCase(filename='archive.tar.gz', suffix='.gz'),
    ))

    def find_storage_issue(self, upload: Upload) -> VaultError | None:
        return UploadPolicy(upload=upload, options=self.options).get_storage_issues()

    @pytest.mark.regression
    @given(upload=allowed_uploads)
    @example(upload=Upload(filename='scan.PNG', size=50)).via('regression: upper-case suffix')
    @example(upload=Upload(filename='photo.png', size=100)).via('at-limit')
    def test_allowed_upload_has_no_issue(self, *, upload: Upload) -> None:
        assert self.find_storage_issue(upload) is None

    @given(upload=oversized_uploads)
    def test_upload_over_the_limit_is_too_large(self, *, upload: Upload) -> None:
        assert isinstance(self.find_storage_issue(upload), UploadTooLargeError)

    @given(case=suffix_cases)
    def test_suffix_is_lower_case(self, *, case: SuffixCase) -> None:
        assert Upload(filename=case.filename, size=1).suffix == case.suffix
```

## Suites

- Test classes never inherit from each other, with two exceptions: a contract suite and a `RuleBasedStateMachine`.
- A contract that several tiers or implementations share is one suite class in a helper file. Its name does not start with `Test`, so pytest does not collect it, and it nests the `Test*` groups. Each tier module holds a bare subclass of the suite. Each tier `conftest.py` defines only the suite's fixtures (`harness`, plus `open_harness` when the suite holds a property), and every other fixture is defined once, in the concept `conftest.py`.
- A property inside a suite takes the session-scoped `open_harness` fixture, which each tier `conftest.py` defines beside `harness`. The test carries `@settings(suppress_health_check=[HealthCheck.differing_executors])` on that test alone, because the same method runs once per tier.

## Assertions

- One claim per `assert`. A collection property collects its failing members into a set and asserts the set is empty, rather than `assert all(...)`, which fails with `False` and names nothing. Existing `all(...)` asserts migrate with the parametrize tests; `.property-tests.yaml` sets `assert-all-any` to warning until then.
- Compare sets, dicts or `Counter`s rather than lists; where order is the behaviour, state it over `itertools.pairwise`.
- Take a value before asserting on it; a state change inside an `assert` disappears under `python -O`.

## Markers

- Custom markers are registered and unknown ones fail collection:

```toml
[tool.pytest]
strict_markers = true
markers = [
    'regression: pins a case that once broke',
    'integration: touches a real backend',
]
```

## Functions

- A module-level test function is right only for a pure function tested through its parameters or `@given` alone: no fixtures, no scenarios, no helpers.
- Once a test needs any of those, it moves into a class, as `TestStoreUpload` above does.

```python
@given(upload=st.builds(Upload))
def test_description_starts_with_the_filename(*, upload: Upload) -> None:
    assert describe_upload(upload).startswith(upload.filename)
```

## Checking

- `make harness.check` runs `test-harness check` over the suite; fix every finding in the tests you write or change. `skills/agents/property-based-testing/references/rules.md` names the fix and docs of each rule.
- To measure what tests are worth, run `uv run test-harness mutants --source FILE TESTS...` or `uv run test-harness replay --grep '^fix' TESTS...`. `skills/agents/property-based-testing/references/test-value.md` explains the report.
