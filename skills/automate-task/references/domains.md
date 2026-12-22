# Kinds of task

Each section lists what to settle with the user before the script is written, with the recommended answer first, and the mistakes that come up most often for that kind. Package names are options to offer, not requirements, and carry no versions; check the current release when the script is written.

## Data

Typical work: clean messy CSV or Excel into validated output with a rejects file, join or aggregate large files, turn JSON lines into validated records.

Settle:

- Input contract: explicit encoding, delimiter and schema (recommended), or detection with warnings.
- Output: Parquet for typed analytical data, JSONL for record exchange, CSV when people open the result.
- Invalid rows: clean output plus a rejects file with row number, field, value and reason (recommended).
- Duplicates: a stable key and a documented winner, first, last or aggregated.
- Scale: in memory, or lazy and streaming when inputs may be large. Options: Polars, DuckDB, the standard csv module for plain row work.

Pitfalls:

- Taking encoding detection as certain; accept the explicit encoding and log what the detector said.
- Stripping one currency symbol instead of handling decimal and thousands separators.
- Inferring date formats; accept configured formats and reject ambiguous dates.
- Turning a bad value into null silently; keep the original value and the reason in the rejects file.
- Validating only after writing; validate first, then check the counts of the written output.

## Files

Typical work: sort, rename, archive, sync or deduplicate folders, generate files from templates, process files as they arrive.

Settle:

- Mutation: dry run first, and an explicit confirmation flag before any deletion or overwrite.
- Reruns: skip outputs that already match (recommended), or overwrite, version or fail.
- Deletion: the OS trash (recommended), or permanent removal only inside a checked root.
- Writes: a temporary file beside the destination, then `os.replace` for generated files.
- Symlinks: not followed by default; followed only inside an explicit boundary.

Pitfalls:

- Following symlinks back into a parent folder or into a duplicate tree.
- Assuming `Path.walk` lists come sorted; sort when the output order matters.
- Using `shutil.copy` where `copy2` keeps the metadata the user needs.
- Extracting archives that write outside the destination; reject absolute and traversal member names.
- Copying a file that is still being written; check size and modification time are stable, or wait for a completion marker.
- Leaving truncated output after an interruption; write beside the destination and replace.

## System administration

Typical work: check disk, service, certificate or host state across machines, restart a service only when it is unhealthy, collect journal records.

Settle:

- Scope: the local host, an explicit host list (recommended), or every eligible host.
- Privilege: an unprivileged account (recommended), a narrow sudo rule, or root only when needed.
- Changes: inspect first and change only when the state differs (recommended); a dry run changes nothing.
- Overlap: skip when a lock is held (recommended), so cron runs never stack.
- Scheduling: cron for one simple command; a systemd service and timer when logs, dependencies or missed runs matter.

Pitfalls:

- Building a command string instead of an argument list without a shell.
- Omitting a timeout on a subprocess call.
- Treating `shlex.split` as sanitizing input; it only tokenizes a reviewed command line.
- Restarting a healthy service on every run.
- Parsing `df` text when `shutil.disk_usage` returns bytes.
- Reading journal text; request JSON output from journalctl instead.
- Disabling certificate verification to get past an error; report expiry separately.

## Network and HTTP APIs

Typical work: pull paginated API data into files, download with checksums, scrape static pages within the site's rules, poll an endpoint until it is healthy.

Settle:

- Client: httpx (recommended, the same API sync and async), requests for sync-only code, aiohttp for async-heavy work, or the standard library for a single request.
- Timeouts: explicit connect, read, write and pool limits, never the defaults alone.
- Retries: transient errors and 429 or 5xx only, with capped exponential backoff that honors `Retry-After`.
- Rate: requests per second and a per-host cap on requests in flight.
- Secrets: an environment variable (recommended), the OS keyring, or a prompt; never an argument or a log line.

Pitfalls:

- Making calls without a timeout, or with unbounded fan-out.
- Retrying every failure, including writes that are not safe to repeat.
- Stopping at the first page of a paginated API; follow the cursor or next link, detect repeats and cap the pages.
- Buffering a large download in memory instead of streaming it to a temporary file.
- Scraping without reading robots.txt; check each URL with `RobotFileParser.can_fetch`.
- Treating a TCP connection as health; make one application-level request.

## CI and release

Typical work: check a pull request's version or changelog, validate a tag, build release notes, publish an artifact with dry run as the default.

Settle:

- Ref: the pull request base and head, a pushed branch, a tag or a manual run; read the commit from the event, not a guess.
- History: full checkout when tags or cross-commit diffs matter, shallow otherwise.
- Mutation: validate only, or publish behind an explicit flag (recommended: dry run by default).
- Repeat runs: refuse to replace an existing release, update it, or count it as success.
- Token: the least-privilege `GITHUB_TOKEN` (recommended), or one named secret.

Pitfalls:

- Assuming the checkout holds the whole history; a default checkout fetches one commit.
- Using the wrong commit identifier for the event.
- Comparing versions as strings; use `packaging.version.Version` and handle an invalid version.
- Leaking tokens, credentialed URLs or whole event payloads into logs and summaries.
- Writing workflow outputs with the wrong format; one `name=value` line per output.
- Calling `gh` without checking that it exists and is authenticated.

## Cloud

Typical work: inventory resources per account and region, tag or clean up by filter, reconcile named resources, copy objects.

Settle:

- Credentials: the environment, SSO, application default credentials or a managed identity; never a key in the source.
- Plan and apply: plan, confirm, then apply (recommended); pass a provider's dry-run parameter only where that API has one.
- Idempotency: reconcile to a desired state with stable names and tags (recommended), or create only when missing.
- Scope: account, region, identifiers and filters, with a confirmation for any broad or destructive run.
- Failures: continue and summarize independent items, then exit non-zero if any failed.

Pitfalls:

- Hard-coding access keys or service-account keys.
- Sharing one boto3 session or resource across threads; clients are generally thread-safe, resources and sessions are not.
- Reading a single response as the full list; use the service's paginators.
- Busy-looping on an asynchronous operation; use waiters or bounded polling with a deadline.
- Multiplying concurrency at several layers; choose one mechanism and cap it.
- Keeping persistent desired state in a script; that belongs in Terraform or another IaC tool.
