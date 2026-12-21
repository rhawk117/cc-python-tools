# Judging findings

A checker finding is a lead. Fix it when the idiom says the same thing more plainly; leave it when the code means something else. A leave reason is shown back to the user, so write it as the reason, not as "false positive".

## Source idioms (python-idioms)

| Finding | Fix when | Leave when |
| --- | --- | --- |
| slicing and index rules (`prefix-compare-slice`, `length-minus-one-index`, ...) | the slice or index encodes an intent the stdlib names: a prefix, a suffix, the last item, the next pair | it takes a range of a sequence the code owns (a page, a window, a chunk), or the index is what the loop is about |
| `reach-through-call` | the middle object does work (a service, repository, client, policy): the outer object is missing a verb | the middle object is plain data, such as a `Path`, a `datetime` or a field of a frozen value; a wrapper method on data adds code and no guarantee |
| `star-concatenation` | almost always; `list(chain(...))` when a real list is needed | a signature demands a tuple and the code builds it once |
| `syntax-error` | always, first: nothing else in that file was checked | never |

Every other rule: read its `docs` link. The rule's intent column says what it replaces; when the flagged code does not do that, leave it.

## Test idioms (test-harness)

- `no-parametrize`, `no-fixture-params`: fix by turning the table into a property with named boundaries as `@example`. When the repository's instruction files keep parametrize, the rule belongs disabled in `.property-tests.yaml`: tell the user instead of setting findings aside one by one.
- `assert-sequence-equality`: fix unless order is the behaviour under test; then the idiom is a pairwise property, which is still a fix.
- `monkeypatch-in-test`: fix when the code can take the value as a parameter. When the code reads process state directly, the fix is a side-effect fixture, which the test writer builds.
- `tier-directory`, `required-profiles`, `assert-rewrite`: these come from the test-harness defaults when the repository has no `.property-tests.yaml`. When the suite's layout differs from the defaults (no `unit`/`integration` folders, no Hypothesis profiles), ask the user whether to add a `.property-tests.yaml` that matches the suite or to change the suite, before picking any of them.

## Instruction files

The scan maps each instruction file to the scanned files it governs. In any folder, `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.claude/CLAUDE.md` and `.claude/AGENTS.md` govern that folder and everything below it. A `.claude/rules/` file governs what its `paths` match, relative to the folder holding its `.claude` folder, and that whole folder when it has no `paths`. `.github/copilot-instructions.md` governs the repository and a `.github/instructions/` file what its `applyTo` matches. Claude Code reads the AGENTS.md files only where no CLAUDE.md is in the same folder or above; other agents read them anyway, so judge by them too.

- An `@path` line imports that file: its conventions belong to the importing file and govern the same paths. Follow imports up to four hops, as Claude Code does.
- A line about workflow, such as how to commit, which command runs the tests or how to name a branch, is not a code convention. Do not record it; use it where it applies (run the test command it names).
- Claude Code concatenates every CLAUDE.md and rule that governs a path; none overrides another. When two of them disagree about the same code, record nothing for that convention and ask the user which wins, naming both files.
- A convention is a sentence that tells code what to do or what to avoid. Turn each into a kebab-case `--rule`, a `--message` saying what this code does wrong, and `--write` when the file shows the replacement.
- Judge only the files the scan says that instruction file governs.
- Skip a convention a checker already covers on the same line.
- `--severity error` when the file says must, never or always; `warning` otherwise.
- When the convention is unclear for the code at hand, record your best reading and start the message with "unclear:", so the user decides at pick time.

## Fixes that reach past the file

A finding whose fix changes a public signature, adds or removes a dependency, or edits ruff, ty or pytest config will block its worker, because workers report those decisions instead of making them. Name these findings when you ask the user what to fix, and pick them only with the user's decision written into the slice.

## Helping the user pick

- Errors before warnings.
- Many findings of one rule: pick the rule, not the numbers.
- A rule that fires in many files makes many slices. Offer a few files first, read what the workers did, then the rest.
