# Fanning out readers

`python-agent-tools:snake-eyes` answers one question about the code and returns facts with `path:line`. It runs on Haiku, never edits, and starts with nothing but the question. Readers run side by side, so they take the wide reading and you keep your context for judging.

## When to send one

Each reader starts without your context, reads the files afresh and reports back, and you then read the report. Send readers when that pays: the reading is wide and splits into independent questions, such as every caller of a widely used name or the findings in many files. Read the code yourself when a handful of reads or searches answers the question, and always for an instruction file or a file a report cites for a fact your plan rests on.

Once you hand a question to a reader, do not redo its reading. A script's hits are leads: open each one, or put it into a reader's question. When the round is larger than the skill allows, do what the skill says about the count; do not change the method to get under it. When you cannot follow a step as written, name the step and the reason before you do anything else instead.

Dispatch every question you can already ask in one message, so they run in parallel, up to about ten at a time. Then send a second round for what the first left open. Two rounds are usually enough; a third means the question is still vague.

## Cutting the questions

Split by whatever keeps each reader inside a few files:

| Reading | One reader per |
| --- | --- |
| what tests assert, which findings hold, what a class changes | file |
| who calls, imports or implements a name | name |
| which code breaks a convention | convention, and per fifteen or so governed files when there are more; one reader for all the files when syntax alone decides the convention, told to find the lines with an `ast` script and open each hit |
| whether a brief still matches the code | slice |

Do not send two readers the same question over the same files. Do not send one reader a list of unrelated questions: it answers the first well and the rest from memory.

## Writing a question

The reader has not seen the conversation, the plan or the other questions. Give it:

- **The question**, answerable from the code alone: "Which functions call `UploadService.store`, and what does each do with the return value?" and not "How do uploads work?".
- **Where to look**: the files or folder, as paths from the repository root. Say when the whole repository is in scope.
- **What each fact should hold**: "for each test: its name, the call it makes, the inputs, the asserted value".
- **The test to apply**, in full, when it is checking a rule. Paste the convention's sentence; do not name the file it came from and hope.

Ask for facts, not decisions. "Is this a good candidate for a property?" is yours to answer; "Do the four rows differ only in their input values?" is the reader's.

## Using the answers

- Open the cited line for every fact the plan, a finding or a deletion rests on. The rest can stand.
- `<inferred>` is a lead. Confirm it, or ask a reader the question that would.
- "None found" counts only for the files under `<covered>`. Send the missing files to another reader.
- When two readers disagree, open both lines. Do not send a third to break the tie.
- A report marked partial hit the reader's turn limit. Split the question and send the rest to new readers.
- A vague report means a vague question. Rewrite the question before sending it again.
