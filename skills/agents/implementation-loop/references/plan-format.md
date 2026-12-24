# Plan format

`.python-agent-tools/plan.yaml` at the repository root. Unknown keys are rejected, so a typo fails `worker-plan check` instead of being ignored.

| Key | Required | Holds |
| --- | --- | --- |
| `goal` | yes | the change the whole plan serves, one sentence; every brief opens with it |
| `slices` | yes | the slices, in any order; `after` decides the order |
| `slices[].name` | yes | lowercase letters, digits and hyphens; unique |
| `slices[].agent` | yes | `pip-squeak` or `hypothetically` |
| `slices[].files` | yes | every file the slice may change or create |
| `slices[].behavior` | yes | what the code does when the slice is done; `check` refuses text still marked FILL IN here or in `done_when` |
| `slices[].done_when` | yes | the command that proves it, and what it should show |
| `slices[].module` | `hypothetically` slices | the source file the tests cover; the mutation run plants faults in it |
| `slices[].tests` | no | existing test files for the test writer to read and keep |
| `slices[].reuse` | no | existing names to call or extend, with their files |
| `slices[].findings` | no | convention findings to fix, one per line |
| `slices[].after` | no | names of slices that must finish first |
| `conventions` | no | top level: `project`, `plugin` or `plugin-where-silent`, the conventions this run follows; the recipe asks it each run |
| `check_commands` | no | top level: the project's check commands, one shell command per entry, as `worker-plan project` printed them; when its `project folder:` line names a folder other than the repository root, write each as `cd 'FOLDER' && COMMAND`, because workers start at the repository root; the final verify runs them |
| `setup_commands` | no | top level: what a fresh checkout needs before the checks run, such as `uv sync --all-packages`; every worker runs them once in its worktree |
| `repository_tests` | no | top level: test commands that cover the whole repository; every brief tells its worker to run them, whatever files changed |
| `behavior_commands` | no | top level: commands whose stdout and exit code the plan must not change; `worker-plan start` records them, `worker-plan behavior` compares them, and every `pip-squeak` brief lists them |
| `stages` | no | top level: the stages the run agreed to, from `contract`, `build`, `tests` and `review` |
| `contract_file` | no | top level: the contract file the contract stage wrote, such as `.python-agent-tools/contracts/NAME.md`; the slices' `behavior` follows its declarations |

A brief also lists the findings `conventions` recorded as fixed in the slice's `files`, read from its findings record in the state folder, so nothing has to be written in the plan for that list.

The implementation-loop recipe sets `conventions`, `check_commands` and `stages` and sets `contract_file` when the contract stage runs. It adds `setup_commands`, `repository_tests` and `behavior_commands` when the change calls for them. `references/recipe.md` says which stage reads and writes which file.

```yaml
goal: Store uploads in batches, one transaction per batch.
conventions: plugin-where-silent
check_commands:
  - uv run ruff check
  - uv run ty check
  - uv run pytest -q
setup_commands:
  - uv sync --all-packages
repository_tests:
  - uv run pytest -q tests/repository
behavior_commands:
  - uv run vault --help
stages: [contract, build, tests]
contract_file: .python-agent-tools/contracts/batch-store.md
slices:
  - name: receipt-type
    agent: pip-squeak
    files: [src/vault/uploads/domain.py]
    behavior: >-
      UploadReceipt is a frozen value holding stored_uploads and upload_problems,
      both sequences.
    done_when: uv run ty check src/vault/uploads passes
  - name: batch-store
    agent: pip-squeak
    files: [src/vault/uploads/services.py, tests/unit/uploads/test_services.py]
    behavior: >-
      UploadService.store_uploads(uploads) checks each upload with UploadPolicy,
      saves the accepted ones in batches of upload_options.batch_size through
      UploadRepository.save_uploads, and returns an UploadReceipt; one rejected
      upload does not stop the rest.
    done_when: >-
      uv run pytest -q tests/unit/uploads passes, including a test that a batch
      with one oversized upload stores the others
    reuse:
      - UploadPolicy and UploadOptions (src/vault/uploads/policy.py, domain.py)
      - MemoryUploadRepository (tests/unit/uploads/fakes.py)
    after: [receipt-type]
  - name: batch-store-properties
    agent: hypothetically
    files: [tests/unit/uploads/test_store_properties.py]
    module: src/vault/uploads/services.py
    tests: [tests/unit/uploads/test_services.py]
    behavior: >-
      Every upload is either stored or comes back as a problem, never both and never
      neither; save_uploads is called once per accepted batch.
    done_when: test-harness check and the mutation run report no open survivors
    after: [batch-store]
```

`worker-plan check` prints this plan as three waves, one slice each.
