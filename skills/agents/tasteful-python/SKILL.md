---
name: tasteful-python
argument-hint: "[file-or-directory ...]"
user-invocable: false
disable-model-invocation: false
license: MIT
description: >-
  Write, review or refactor Python with deliberate design (frozen values, policy classes, dependency
  injection through default_factory, explicit names, no reach-through) and replace hand-rolled code,
  above all slicing and index arithmetic, with the stdlib idiom that names it. Ships an idiom
  checker that reports each hand-rolled pattern with the idiom to write instead.
when_to_use: >-
  Use whenever writing or changing Python, reviewing a Python diff, or adding an idiom rule to the
  checker. Typical requests are "add a service for X", "refactor this module", "review this Python
  change", "is there a stdlib way to do this", "why did the checker flag this slice" and "add an
  idiom rule for Y".
compatibility: >-
  Requires uv and Python 3.14 or newer. Runs the plugin's idiom-check command, which uv installs
  into a cache folder on first run.
paths:
  - "**/*.py"
  - "**/*.pyi"
allowed-tools:
  - Bash(idiom-check *)
---

# Tasteful Python

Linters and type checkers enforce the mechanical rules. This skill holds the judgment they cannot see.
Apply the reason behind each rule, not its surface shape. Examples show the target shape;
copy the shape, never the names.

## Which rules apply

The design rules below apply to every Python change. The house style in the House style section at the end (comments, docstrings and the 300-line file limit) is the plugin's own convention. It applies by the conventions choice the run recorded, which the brief prints on its `Conventions:` line:

- `plugin`: house style applies in full.
- `plugin-where-silent`, or `Conventions: no choice recorded.`: house style applies only where the project's own instruction files say nothing on that point.
- `project`: house style does not apply. The project's conventions are the whole standard for those points, and the design rules still guide the code.

Write for the project's own Python version, the `requires-python` in its `pyproject.toml`, not for the 3.14 this plugin needs. Use only the syntax and stdlib that version has.

## Workflow

Paths given when the skill was invoked: $ARGUMENTS. When there are any, run the idiom checker on them first and judge each finding against the sections below before changing anything.

1. Before writing, read the sections below that match the change.

2. After writing or changing Python, run the idiom checker on the files you touched. `idiom-check` is on the Bash tool's PATH while this plugin is enabled:

   ```sh
   idiom-check check src/package/module.py tests/unit
   ```

   It takes files or folders, skips hidden folders and what the project's `.gitignore` files ignore, and prints each finding as `path:line:col`, the rule, its intent, and the idiom to write instead. Exit code 1 means it found something. Add `--format json` to read the findings as one JSON array (path, line, column, end_line, end_column, rule, category, severity, intent, matched, write, docs), or `--format markdown` for a report grouped by file with each finding's code and its rewrite.

3. A finding is a lead, not a verdict. Rewrite it when the idiom says the same thing more plainly; leave it when the code means something else (a copy you need, an index the loop really uses).

4. To add an idiom, work in a checkout of this plugin's repository, because the installed copy is replaced on every update. Add a rule to `packages/idioms/src/python_idioms/assets/idioms.yaml`, with its patterns under `match: {matcher: pattern, patterns: [...]}`; an empty list lists the idiom in the table only. A pattern is Python with metavariables: `$NAME` matches one expression, one statement when it stands alone on a line, or any identifier where Python expects a name (`def $NAME`, `self.$MEMBER`); a repeated `$NAME` must match the same code; `$$NAME` at the end of a list matches the rest of it, possibly nothing (arguments, `**$$OPTIONS` keywords, a block's statements), and `def $NAME($$PARAMETERS)` matches any parameter list. Keyword arguments match in the order written, and a call with an extra keyword does not match, which is how a rule requires a keyword to be absent. A pattern may be a whole statement such as a `class`, `def`, `if` or `try` block. Every rule with a pattern carries `match` and `ignore` examples. Then regenerate the table and verify:

   ```sh
   bin/idiom-check table > skills/agents/tasteful-python/references/idioms.md
   bin/idiom-check verify
   ```

   `verify` fails when a rule misses its own examples, matches an ignore example, writes a `$NAME` its patterns never bind, when the table is stale (it prints the diff), or when the checker's own code or this skill's templates break any rule. A project can keep its own catalog with `--rules path/to/idioms.yaml --reference path/to/idioms.md`.

## Templates

Start new files from `${CLAUDE_SKILL_DIR}/assets/templates/` and rename everything: the templates show the shape, the upload and command names are placeholders.

| Template | Copy it when |
| --- | --- |
| `package/uploads/` | Starting a concept package. One file per role: `errors.py`, `domain.py` (values and options), `policy.py`, `repository.py` (the Protocol plus its SQLite implementation and transaction guard), `services.py` (a batch method and the command that runs and logs it), `log.py` (the domain logger), `factory.py` (the edge that wires the graph), `cli.py` and `__main__.py` (argv, exit codes, injected streams, logging config). |
| `snippets/options.py` | Adding tunables: frozen options, derived properties, presets, `copy.replace`, the `X \| None` fallback. |
| `snippets/guard.py` | A resource that must only be used inside a guard: atomic file write that translates `OSError`. |
| `snippets/builder.py` | Assembling an object from parts other modules own: an intent method returning `Self`. |
| `snippets/worker_pool.py` | Concurrent workers draining a queue inside a `TaskGroup`, with a real loop exit. |

## Design spine

- Make illegal states unrepresentable: narrow types, `Literal` aliases, enums and frozen values so wrong code fails to typecheck. Spend rigor there, never on micro-optimizations.
- Count semantic units (things that can independently be wrong), not lines. Separate named expressions beat dense one-liners and nested comprehensions.
- Abstract only when it buys a guarantee or a testing seam. Ask what the abstraction costs to change later.
- Procedural OO: frozen public data and policy types define the domain, module-level functions move values through it, dependencies are built at the edge and injected, side effects are pushed outward.
- Push each decision to the layer that holds the information it needs.
- Never hand-roll what the stdlib, an installed package or the codebase's own helpers already own (see Reach for the stdlib). Never override a default without a demonstrated issue.
- File names carry the layer, with the same roles in every concept package: `domain.py`, `schemas.py`, `store.py` or `repository.py`, `services.py` or `use_cases.py`, `policy.py`, `errors.py`, `util.py`. Any of them may grow into a package.

## Naming

- Functions and methods are verb plus object: `write_observation_reports()`, `select_oversized_uploads()`, `handle_job()`. A bare verb is fine only on a method whose receiver already names the object (`command_router.dispatch(...)`).
- A function or method that takes a collection carries the plural noun: `store_uploads(uploads)`.
- Members are named for what they hold: a service holds `upload_repository` and `upload_options`. A class whose own name supplies the concept drops the prefix, so `UploadPolicy` holds `upload` and `options`. `storage`, `intake`, `data` and `manager` tell the reader nothing.
- Locals name the thing, not its stage in a computation: `oversized_uploads`, never one `pipeline` or `result` reassigned down a chain.

## Encapsulation

- An object that does work (orchestration, I/O, anything beyond plain data) is used through its own verbs and never reached into. `app.upload_service.upload_repository.save_uploads(...)` couples the caller to two layers of someone else's insides; the service is missing a verb.
- A class holds the specific collaborator it calls. When the caller has an aggregate (a container of use cases, application state), the edge factory unpacks it and injects only the piece each class needs.
- A Protocol is the encapsulation seam. A factory returns the Protocol, so callers see only its verbs while the implementation stays public and testable on its own. Methods one caller never uses are effectively private to that caller, which is fine.
- No underscore-prefixed classes or members. Immutability over underscores; interfaces over privacy.
- State changes only through its owner's intent methods (`mount()`, `cancel()`), designed around the use case so a caller never has a reason to touch the attribute.
- A loop that calls a use case or repository once per item is a missing batch method: one call per batch, the owner holds the transaction, and each item's outcome comes back as a value (`store_uploads` below).
- Orchestration states its intent up front and isolates the parts; whatever loops or schedules the flow is a separate class that depends on it. A lone step never becomes its own class: it joins the class whose members it shares, or becomes a verb on the collaborator that owns what it acts on.
- When a linter cap (arguments, locals, statements, nesting) blocks code, the fix is a class and a closer look at how data flows. Tuple returns and generator chains that only dodge the count are slop.

## Classes and values

- Pick the type by boundary: internal values are `@dataclass(slots=True, kw_only=True, frozen=True)`; values that cross a wire or are allocated per item on a hot path are `msgspec.Struct` with `frozen=True, kw_only=True`, plus `gc=False` when it can never sit in a reference cycle; untrusted input is validated by Pydantic.
- A changed frozen value is a new value: `copy.replace(options, max_bytes=1_024)` works on dataclasses and msgspec Structs alike. Never `object.__setattr__`; a value that genuinely changes over its life is a mutable class.
- Three kinds of class:
  - Data: public fields plus a few derived properties.
  - Policy: everything one concept knows about its own validity. Built from the value it checks plus injected options, it exposes derived values and predicates as properties, helpers over that state, and one or more verdict methods: `get_<noun>_problem()` returns the first error or `None`, `get_<noun>_issues()` returns all of them. Each walks several facets with guard clauses. The call site raises.
  - Orchestration: a frozen dataclass holding injected collaborators (use cases, services, unit of work). It raises directly on what a collaborator reports, such as a record that already exists; conditions computed from the value itself belong to a policy.

```python
class UploadTooLargeError(VaultError):
    def __init__(self, *, filename: str, limit: int) -> None:
        self.filename = filename
        self.limit = limit
        super().__init__(f'{filename} exceeds {limit} bytes')


type UploadStorageProblem = EmptyUploadError | UploadTooLargeError | UnsupportedUploadTypeError


@dataclass(slots=True, kw_only=True, frozen=True)
class Upload:
    filename: str
    size: int

    @property
    def suffix(self) -> str:
        return PurePath(self.filename).suffix.lower()


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadOptions:
    max_bytes: int = 10_000_000
    allowed_suffixes: tuple[str, ...] = ('.png', '.jpg')
    batch_size: int = 100

    @classmethod
    def for_documents(cls) -> Self:
        return cls(max_bytes=50_000_000, allowed_suffixes=('.pdf', '.md'))


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadPolicy:
    upload: Upload
    options: UploadOptions = field(default_factory=UploadOptions)

    @property
    def is_empty(self) -> bool:
        return self.upload.size == 0

    @property
    def is_oversized(self) -> bool:
        return self.upload.size > self.options.max_bytes

    @property
    def has_allowed_type(self) -> bool:
        return self.upload.suffix in self.options.allowed_suffixes

    def get_storage_problem(self) -> UploadStorageProblem | None:
        if self.is_empty:
            return EmptyUploadError(filename=self.upload.filename)

        if self.is_oversized:
            return UploadTooLargeError(
                filename=self.upload.filename,
                limit=self.options.max_bytes,
            )

        if not self.has_allowed_type:
            return UnsupportedUploadTypeError(suffix=self.upload.suffix)

        return None
```

- A method belongs on a class only if it reads that instance's fields; otherwise it is a module-level function.
- Named presets of one concrete type are `@classmethod`s returning `Self` (`UploadOptions.for_documents()`). A factory that returns a Protocol is a module-level function, so callers never see the implementing type.
- No hand-written `__init__` except for exception classes (see Errors) and genuinely abstract concepts; abstract concepts always declare `__slots__`. No `ClassVar` on dataclasses.
- Inherit only from the application's exception hierarchy, `Protocol`, `StrEnum` or `IntEnum`, and `msgspec.Struct` or `BaseModel` (one project base may set shared config such as `rename='camel'`). Everything else is composition.
- Keep Protocols minimal; only resource-owning implementations are context managers. Always `@runtime_checkable`; it catches renamed or missing members at `isinstance`, not changed signatures, which ty catches at `repo: Repository = MemoryRepository()`.
- Behavior handed to another object is a class with a verb method (`event_handler.handle_job(job)`) typed by a Protocol, never a `__call__` Protocol, a closure or a lambda. When an API itself takes a callable, pass a bound verb method or a factory function (`map(self.get_upload_problem, uploads)`, `field(default_factory=UploadOptions)`).
- Values with different lifetimes live in different objects (per-line state apart from per-document state). Group state by concern, never one god object.
- A behaviorless set of related strings is a `Literal` alias. Use a `StrEnum` with `auto()` only when members carry behavior as properties or `.format()` templates (`@property def slash(self) -> str: return f'/{self}'`), and `IntEnum` when order means something. No enums carrying data.
- No module-level mutable reference types, import-time I/O, constructors doing real work, generic setters, or `del` (use `dict.pop`).
- Operators in runtime code, defined or consumed, must be guessable by a reader who does not know the operand types. `path /= other` makes no sense, so use `Path.joinpath()` instead of `/`. Type expressions such as `X | None` are exempt.

## Dependency injection

`field(default_factory=...)` is how a class gets its tunables and pure collaborators, and every injected field is a test seam: a test passes exactly the field it cares about and everything else keeps its real default. No monkeypatching, no setup helpers that rebuild the object graph.

- Options and pure in-memory collaborators (formatters, report writers, routers, registries) default through `field(default_factory=...)`. The factory is a class or a named module-level function, never a lambda.
- Collaborators that do I/O (filesystem, network, database, subprocess) have no default. The edge factory builds them and injects them, so the class's module imports only their Protocol.
- Tunables live in a frozen options dataclass with defaults and derived properties. When several parameters thread through helpers, collapse them into an options object or a class that holds it.
- Functions cannot use `default_factory`: they take `options: X | None = None` and fall back with `options = options or X()`.

```python
@runtime_checkable
class UploadRepository(Protocol):
    def save_uploads(self, uploads: Sequence[Upload]) -> list[StoredUpload]: ...

    def get_by_filename(self, filename: str) -> StoredUpload | None: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadReceipt:
    stored_uploads: Sequence[StoredUpload]
    upload_problems: Sequence[UploadStorageProblem]


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadService:
    upload_repository: UploadRepository
    upload_options: UploadOptions = field(default_factory=UploadOptions)

    def get_upload_problem(self, upload: Upload) -> UploadStorageProblem | None:
        policy = UploadPolicy(upload=upload, options=self.upload_options)
        return policy.get_storage_problem()

    def store_uploads(self, uploads: Sequence[Upload]) -> UploadReceipt:
        upload_problems = list(map(self.get_upload_problem, uploads))
        accepted_uploads = compress(uploads, map(is_none, upload_problems))
        batch_size = self.upload_options.batch_size
        upload_batches = batched(accepted_uploads, batch_size, strict=False)
        stored_batches = map(self.upload_repository.save_uploads, upload_batches)
        return UploadReceipt(
            stored_uploads=list(chain.from_iterable(stored_batches)),
            upload_problems=list(filter(None, upload_problems)),
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadReportOptions:
    problem_indent: str = '\t'
    problem_width: int = 72


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadReportWriter:
    report_options: UploadReportOptions = field(default_factory=UploadReportOptions)

    def describe_problem(self, problem: UploadStorageProblem) -> str:
        width = self.report_options.problem_width
        problem_text = textwrap.shorten(str(problem), width=width, placeholder='...')
        return f'{self.report_options.problem_indent}{problem_text}'

    def write_upload_report(self, receipt: UploadReceipt) -> str:
        summary_lines = [
            f'Stored:\t{len(receipt.stored_uploads)}',
            f'Rejected:\t{len(receipt.upload_problems)}',
        ]
        problem_lines = map(self.describe_problem, receipt.upload_problems)
        return '\n'.join(chain(summary_lines, problem_lines))


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadCommand:
    upload_service: UploadService
    upload_report_writer: UploadReportWriter = field(default_factory=UploadReportWriter)

    def run_upload_command(self, uploads: Sequence[Upload]) -> str:
        receipt = self.upload_service.store_uploads(uploads)
        return self.upload_report_writer.write_upload_report(receipt)
```

- `UploadCommand` shows the split: the I/O-backed service has no default, the pure report writer does. A unit test writes `UploadService(upload_repository=MemoryUploadRepository())`; a test of the size limit adds `upload_options=UploadOptions(max_bytes=10)` and nothing else changes.
- `store_uploads` is the batch method: one repository call per batch, and every rejected upload comes back in the receipt instead of aborting the rest.
- `textwrap.shorten` is why a problem fits one report line: it collapses the newlines and runs of spaces inside an error message and cuts on a word boundary. `str(problem)[:72] + '...'` does neither.
- The edge factory lives in its own module and is the only place that imports the real backend. Integration tests call it with their own root and options.

```python
def create_upload_command(root: Path, upload_options: UploadOptions | None = None) -> UploadCommand:
    upload_options = upload_options or UploadOptions()
    upload_repository = DirectoryUploadRepository(root=root)
    upload_service = UploadService(
        upload_repository=upload_repository,
        upload_options=upload_options,
    )
    return UploadCommand(upload_service=upload_service)
```

## Builders that return Self

- A frozen class may own a mutable container as long as only its own intent methods change it. An intent method that adds to that container returns `Self`, so the edge factory assembles the object from parts owned by separate feature modules in one expression, and the class never imports the parts.
- Lookup tables are dicts keyed by a `Literal` alias (an enum only when the key carries behavior), owned by a class with a clear lifecycle and filled through an intent method, never at module level. Values share one Protocol with a verb method.

```python
type CommandName = Literal['join', 'leave', 'kick', 'mute']


@runtime_checkable
class CommandHandler(Protocol):
    def handle(self, user: str) -> str: ...


type CommandHandlers = dict[CommandName, CommandHandler]


@dataclass(slots=True, kw_only=True, frozen=True)
class JoinHandler:
    room: Room

    def handle(self, user: str) -> str:
        return f'{user} joined {self.room.name}'


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandRouter:
    command_handlers: CommandHandlers = field(default_factory=dict)

    def mount(self, command_handlers: CommandHandlers) -> Self:
        self.command_handlers.update(command_handlers)
        return self

    def dispatch(self, command_name: CommandName, user: str) -> str:
        return self.command_handlers[command_name].handle(user)


def create_room_commands(room: Room) -> CommandHandlers:
    return {'join': JoinHandler(room=room), 'leave': LeaveHandler(room=room)}


def create_command_router(room: Room, moderation_log: ModerationLog) -> CommandRouter:
    return (
        CommandRouter()
        .mount(create_room_commands(room))
        .mount(create_moderation_commands(room, moderation_log))
    )
```

- A conditional part is a plain statement on the built object (`if options.allow_moderation: command_router.mount(...)`), never a ternary inside the chain.

## Resources

- A managed resource has a lifecycle visible at a glance: a context manager owns acquire and release. Compose dynamic sets with `AsyncExitStack` and run concurrent work in `asyncio.TaskGroup`.
- Expose intent methods such as `cancel()` or `terminate()` instead of handing callers the raw resource or signals. Never yield a handle to an internal object a caller could poke.
- Decorators use `functools.wraps`.

## Typing

- Declare long, repeated or constrained types once. Plain aliases use PEP 695 `type` (`type Uploads = Iterable[Upload]`, `type Pair[T] = tuple[T, T]`). An `Annotated` alias is a plain assignment (`Port = Annotated[int, Field(gt=0)]`). Never write `Annotated[...]` inline in a field or parameter, and never put `None` inside it: `port: Port | None = None`.
- Annotate contextmanager functions as `Generator[...]`.
- When the project uses ruff, project-local msgspec or Pydantic base classes go in its `runtime-evaluated-base-classes`.
- Every lint or type suppression states its reason.

## Control flow

- The walrus operator is welcome where it removes a repeated call.
- Pipelines: a class holding the shared options, a method that selects items and a function that maps one item, composed with `map`, `filter`, `itertools` and `operator`. Functions that need no instance state stay at module level.
- Search with `next(<generator>, default)`. A loop that does work runs to completion: no `return` and no `break` inside it.
- Never `while True`. Write the real exit condition, usually with a walrus, or expose an intent control such as `terminate()`.

```python
type Uploads = Iterable[Upload]


def describe_upload(upload: Upload) -> str:
    return f'{upload.filename}\t{upload.size}'


def find_upload_by_filename(uploads: Uploads, filename: str) -> Upload | None:
    return next((upload for upload in uploads if upload.filename == filename), None)


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadAudit:
    upload_options: UploadOptions = field(default_factory=UploadOptions)

    def create_upload_policy(self, upload: Upload) -> UploadPolicy:
        return UploadPolicy(upload=upload, options=self.upload_options)

    def select_oversized_uploads(self, uploads: Uploads) -> Uploads:
        upload_policies = map(self.create_upload_policy, uploads)
        oversized_policies = filter(attrgetter('is_oversized'), upload_policies)
        return map(attrgetter('upload'), oversized_policies)

    def describe_oversized_uploads(self, uploads: Uploads) -> list[str]:
        oversized_uploads = self.select_oversized_uploads(uploads)
        return list(map(describe_upload, oversized_uploads))

    def are_all_oversized(self, uploads: Uploads) -> bool:
        upload_policies = map(self.create_upload_policy, uploads)
        return all(map(attrgetter('is_oversized'), upload_policies))


async def drain_jobs(inbox: asyncio.Queue[Job | None], job_handler: JobHandler) -> None:
    while job := await inbox.get():
        await job_handler.handle_job(job)
```

- Avoid `match`; guards or a dict dispatch read better.
- `else` appears only in a standalone one-line ternary, `name = a if cond else b`. Never `else` or `elif` blocks, `for`/`else`, `try`/`else`, or a ternary nested inside a call or f-string. Restructure with guard clauses, early returns, inverted conditions or extraction, and separate consecutive `if` blocks with a blank line.
- Truthy checks by default: `x = x or make_default()` and walrus truthiness. Test `is None` where 0, `''`, an empty container or any object defining `__len__` or `__bool__` (fakes, repositories, collections) is a legitimate value, because an injected empty fake is falsy and would be silently replaced.

## Reach for the stdlib

A slice takes a range of a sequence you own. A slice or index that encodes an intent the stdlib already names (a prefix, a suffix, the last item, the next pair) is an unnamed function with an off-by-one waiting in it. The same holds for counting, grouping, averaging and formatting by hand: `str` methods, `string`, `collections`, `itertools`, `operator`, `math`, `statistics` and `textwrap` already own them, tested.

Text whose interpolated values need processing (escaping for Markdown or HTML, parameters for SQL, quoting for a shell) is a t-string handed to a renderer, not an f-string: the renderer iterates the `Template` and sees each value before it joins the text, so escaping cannot be forgotten. `${CLAUDE_SKILL_DIR}/../../../packages/idioms/src/python_idioms/services/markdown.py` is a working example.

`${CLAUDE_SKILL_DIR}/references/idioms.md` lists every idiom by intent, with the hand-rolled form it replaces and its docs link. Read it before writing a slice, an index into a sorted copy, a counting dict or a hand-rolled helper.

## Errors

- One exception class per failure, defined in the application's own exception hierarchy, never on invented category bases such as `NotFoundError`. Its hand-written `__init__` builds the message from typed keyword fields. No `__slots__` on exceptions.
- Raise as close to the cause as possible. Translate with `raise NewError(...) from err`.
- A function that exists solely to raise is always wrong: return the exception instance, or `None` when there is no error, so tests assert on fields and the call site's `raise` makes control flow explicit.
- Make the safe path the only path: anything that must run inside a guard is handed out only by that guard. Here the write unit exists only inside the context manager that translates its errors, so no caller can forget the translation.

```python
@contextmanager
def write_entries(path: Path, spec: DatabaseSpec) -> Generator[DatabaseUnit]:
    with closing(open_database(path, spec)) as database, database.write() as unit:
        try:
            yield unit
        except DuplicateRowError as error:
            raise DuplicateEntryError(path=path) from error


def add_entry(path: Path, spec: DatabaseSpec, entry: NewEntry) -> None:
    with write_entries(path, spec) as unit:
        unit.run(INSERT_ENTRY, entry)
```

- `main()` returns an exit code; the module guard does `raise SystemExit(main())`.

## Logging

- Size decides the library: stdlib `logging` for tools, configured once with `logging.config.dictConfig` at the entry point; structlog for larger services.
- Every module logs through `logging.getLogger(__name__)`, never through the root `logging.info(...)`.
- A concept's events go through one domain logging class (`UploadLog` in the package template) with an intent method per event, kept out of the application flow. Its methods pass `stacklevel=2`, so each record points at the line that called the intent method.
- Pass values as arguments, `logger.info('stored %s uploads', count)`, so a disabled level skips the formatting.
- Inside an `except` block, `logger.exception(...)` records the traceback; `logger.error(str(error))` keeps only the message.
- Long-lived services stamp every record with the full date in UTC (`Formatter.converter = time.gmtime`).
- Diagnostics go to logging; the program's output goes to its injected stdout.

## House style

These rules are the plugin's convention, not a design rule. They apply as the Which rules apply section at the top says: under `plugin`, and under `plugin-where-silent` or no recorded choice only where the project is silent. They do not apply under `project`.

- Zero comments. A module docstring is the only prose allowed in code. If you need a comment to explain the code, the implementation is wrong by design.
- The user marks notes with `::<marker-name>::` delimiters for grepping. Leave them in place and never add your own.
- Docstrings are allowed only when a framework turns them into metadata (FastAPI routes, MCP tools).
- No Python file over 300 lines.
