"""Writes the nightly report: one Markdown body for the step summary and the GitHub issue.

The first line marks the issue as this workflow's, and the second holds a fingerprint of what
is broken, so the publishing script can tell a new failure from the one already reported.
Outputs `needs-attention` and `fingerprint` go to GITHUB_OUTPUT.
"""

import argparse
import os
from dataclasses import dataclass
from hashlib import sha256
from itertools import accumulate, chain, takewhile
from pathlib import Path
from typing import TYPE_CHECKING

from mutation import MutationJob, load_mutation
from suites import SuiteJob, load_suite

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from mutation import MutationOutcome
    from suites import SuiteOutcome

ISSUE_MARKER = '<!-- nightly-report -->'
BODY_CHARACTERS = 60_000


@dataclass(slots=True, kw_only=True, frozen=True)
class NightlyRun:
    url: str
    sha: str
    seed: str

    @property
    def jobs(self) -> tuple[SuiteJob, SuiteJob]:
        tests = SuiteJob(
            title='Full test suite',
            artifact='nightly-tests',
            result=os.environ['TESTS_RESULT'],
            rerun=(
                f'HYPOTHESIS_PROFILE=ci uv run pytest --no-cov --randomly-seed={self.seed} {{test}}'
            ),
        )
        properties = SuiteJob(
            title='Deep Hypothesis run',
            artifact='nightly-properties',
            result=os.environ['PROPERTIES_RESULT'],
            rerun=(
                'HYPOTHESIS_PROFILE=nightly uv run pytest --no-cov'
                f' --randomly-seed={self.seed} --hypothesis-seed={self.seed} {{test}}'
            ),
        )
        return tests, properties


@dataclass(slots=True, kw_only=True, frozen=True)
class NightlyReport:
    run: NightlyRun
    suites: Sequence[SuiteOutcome]
    mutation: MutationOutcome

    @property
    def needs_attention(self) -> bool:
        return self.mutation.needs_attention or any(item.needs_attention for item in self.suites)

    @property
    def fingerprint(self) -> str:
        suites = chain.from_iterable(item.fingerprints for item in self.suites)
        broken = sorted((*suites, *self.mutation.fingerprints))
        return sha256('\n'.join(broken).encode()).hexdigest()

    def render_introduction(self) -> str:
        return (
            f'Latest nightly run: [logs and artifacts]({self.run.url}), commit {self.run.sha},'
            f' seed {self.run.seed}. The workflow rewrites this text every night and closes the'
            ' issue when everything passes.'
        )

    def render_overview(self) -> str:
        checks = [(item.job.title, item.needs_attention, item.status) for item in self.suites]
        checks.append(('Mutation testing', self.mutation.needs_attention, self.mutation.status))
        marks = {True: ':x:', False: ':white_check_mark:'}
        rows = (f'| {marks[broken]} | {title} | {status} |' for title, broken, status in checks)
        return '\n'.join((
            ISSUE_MARKER,
            f'<!-- fingerprint:{self.fingerprint} -->',
            self.render_introduction(),
            '',
            '| | Check | Result |',
            '| --- | --- | --- |',
            *rows,
        ))

    def render_setup(self) -> str:
        return '\n'.join((
            'Every command below runs from the repository root at the tested commit:',
            '',
            '```sh',
            f'git switch --detach {self.run.sha}',
            'uv sync --locked --all-packages --group check --group test',
            '```',
        ))

    def iter_sections(self) -> Iterator[str]:
        yield self.render_overview()
        yield self.render_setup()
        yield from filter(None, (item.render() for item in self.suites))
        yield from self.mutation.iter_sections()

    def render(self) -> str:
        sections = list(self.iter_sections())
        lengths = accumulate(len(section) + 2 for section in sections)
        fitting = len(list(takewhile(BODY_CHARACTERS.__gt__, lengths)))
        kept = sections[:fitting]
        if fitting < len(sections):
            kept.append(
                f'The rest did not fit: download the artifacts of [the run]({self.run.url}).'
            )
        return '\n\n'.join(kept) + '\n'


def write_outputs(report: NightlyReport) -> None:
    attention = str(report.needs_attention).lower()
    with Path(os.environ['GITHUB_OUTPUT']).open('a', encoding='utf-8') as outputs:
        outputs.write(f'needs-attention={attention}\nfingerprint={report.fingerprint}\n')


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='report',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--score-floor', type=int, required=True, help='percent, per package')
    parser.add_argument('--run-url', required=True)
    parser.add_argument('--sha', required=True)
    parser.add_argument('--seed', required=True)
    return parser


def main() -> int:
    arguments = create_parser().parse_args()
    root = Path.cwd()
    run = NightlyRun(url=arguments.run_url, sha=arguments.sha, seed=arguments.seed)
    job = MutationJob(result=os.environ['MUTATION_RESULT'], score_floor=arguments.score_floor)
    mutation = load_mutation(job, arguments.artifacts, root)
    suites = [load_suite(job, arguments.artifacts, root) for job in run.jobs]
    report = NightlyReport(run=run, suites=suites, mutation=mutation)
    arguments.output.write_text(report.render(), encoding='utf-8')
    write_outputs(report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
