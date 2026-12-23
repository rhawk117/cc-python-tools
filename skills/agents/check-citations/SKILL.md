---
name: check-citations
description: >-
  How to prove the line references in a report with this plugin's check_citations tool: the citation
  form it reads, what counts as a failure, and why a passing result can still leave citations
  unread.
when_to_use: >-
  Use before calling check_citations, or before returning or saving a report that cites lines of
  Python code.
user-invocable: false
disable-model-invocation: false
allowed-tools:
  - mcp__plugin_python-agent-tools_python-facts-mcp__check_citations
---

# Check citations

`check_citations`, a tool of the plugin's `python-facts-mcp` server, checks that each cited line exists and holds the text quoted from it. It does not check the claim made about the line. Pass `text` for a report you return and `path` for a Markdown file in the project, never both.

## The form it reads

Write each citation as `path.py:line` or `path.py:start-end`, relative to the project root, and put the quoted code in backticks after it on the same line:

- `src/shop/cart.py:12` `return total`

A citation with no quote fails, and so does a quote that is not in the cited lines. A table row with no citation is reported too. Nothing inside a fenced block is read.

When your report has another format, with the path and line in separate fields or with no quotes, check a copy of its citations written in this form and return the report in its own format.

## Read the result

1. Correct or drop each citation under `failures` and each row under `uncited_rows`, then run it again.
2. `passed` is also true when no citation was read, so count every reference to a line of code in the report, in whatever form you wrote it and repeats included, and compare that count with `checked` in the result.
3. A smaller `checked` means citations were not read. Rewrite each unread one in the form above, or drop it when it cites a file that is not `.py`, and run it again.
4. When you dropped a citation, drop the claim that rested on it and correct any count in the report.
