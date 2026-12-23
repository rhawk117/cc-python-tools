from collections import Counter, defaultdict
from itertools import chain, pairwise
from operator import attrgetter
from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.baseline import Definition, DefinitionSurvey
from worker_orchestration.services.plans.definitions import DefinitionPair, compare_definitions

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from worker_orchestration.services.plans.definitions import DefinitionReport

type Entry = tuple[str, str]
type Files = Mapping[str, Sequence[Entry]]

PATHS = ('a.py', 'b.py', 'pkg/c.py')
MOVED_PATHS = ('new/a.py', 'new/b.py')
NAMES = ('load', 'save', 'Store')
DIGESTS = ('d1', 'd2', 'd3')

entries = st.tuples(st.sampled_from(NAMES), st.sampled_from(DIGESTS))
files = st.dictionaries(st.sampled_from(PATHS), st.lists(entries, max_size=4))
filled_files = st.dictionaries(
    st.sampled_from(PATHS), st.lists(entries, min_size=1, max_size=4), min_size=1
)
unparsed_paths = st.lists(st.sampled_from(('broken.py', 'pkg/broken.py')), unique=True)
two_paths = st.lists(st.sampled_from(PATHS), min_size=2, max_size=2, unique=True)


def create_survey(tree: Files, unparsed: Sequence[str] = ()) -> DefinitionSurvey:
    definitions = [
        Definition(path=path, name=name, digest=digest)
        for path, body in tree.items()
        for name, digest in body
    ]
    return DefinitionSurvey(definitions=definitions, unparsed=unparsed)


surveys = st.builds(create_survey, files, unparsed_paths)


def group_by_path(placed: Iterable[tuple[str, Entry]]) -> Files:
    tree: defaultdict[str, list[Entry]] = defaultdict(list)
    for path, entry in placed:
        tree[path].append(entry)

    return tree


def add_entries(tree: Files, path: str, added: Sequence[Entry]) -> Files:
    return {**tree, path: list(chain(tree.get(path, ()), added))}


def get_reported_before(report: DefinitionReport) -> Counter[Definition]:
    pairs = chain(report.moved, report.changed)
    return Counter(chain(map(attrgetter('before'), pairs), report.gone))


def get_reported_after(report: DefinitionReport) -> Counter[Definition]:
    pairs = chain(report.moved, report.changed)
    return Counter(chain(map(attrgetter('after'), pairs), report.new))


def assert_only_moved_pairs(before: DefinitionSurvey, after: DefinitionSurvey) -> None:
    report = compare_definitions(before, after)

    left = Counter(before.definitions) - Counter(after.definitions)
    arrived = Counter(after.definitions) - Counter(before.definitions)
    altered = {
        pair
        for pair in report.moved
        if (pair.before.name, pair.before.digest) != (pair.after.name, pair.after.digest)
    }
    assert report.only_moved
    assert Counter(pair.before for pair in report.moved) == left
    assert Counter(pair.after for pair in report.moved) == arrived
    assert not altered


class TestCompareDefinitions:
    @given(survey=surveys)
    def test_a_survey_compared_with_itself_reports_nothing(
        self, *, survey: DefinitionSurvey
    ) -> None:
        report = compare_definitions(survey, survey)

        assert not report.moved
        assert not report.changed
        assert not report.gone
        assert not report.new
        assert report.only_moved is not bool(survey.unparsed)

    @given(before=surveys, after=surveys)
    def test_swapping_the_surveys_swaps_gone_and_new(
        self, *, before: DefinitionSurvey, after: DefinitionSurvey
    ) -> None:
        forward = compare_definitions(before, after)
        backward = compare_definitions(after, before)

        assert Counter(forward.gone) == Counter(backward.new)
        assert Counter(forward.new) == Counter(backward.gone)

    @given(before=surveys, after=surveys)
    def test_each_definition_lands_in_at_most_one_list(
        self, *, before: DefinitionSurvey, after: DefinitionSurvey
    ) -> None:
        report = compare_definitions(before, after)

        reported_before = get_reported_before(report)
        reported_after = get_reported_after(report)
        all_before = Counter(before.definitions)
        all_after = Counter(after.definitions)
        assert reported_before <= all_before
        assert reported_after <= all_after
        assert all_before - reported_before == all_after - reported_after

    @given(
        digests=st.fixed_dictionaries(dict.fromkeys(NAMES, st.sampled_from(DIGESTS))),
        moves=st.lists(
            st.tuples(st.sampled_from(NAMES), st.sampled_from(PATHS), st.sampled_from(PATHS)),
            max_size=8,
        ),
    )
    def test_moving_definitions_between_files_yields_only_moved_pairs(
        self, *, digests: dict[str, str], moves: list[tuple[str, str, str]]
    ) -> None:
        before = group_by_path((source, (name, digests[name])) for name, source, _ in moves)
        after = group_by_path((target, (name, digests[name])) for name, _, target in moves)

        assert_only_moved_pairs(create_survey(before), create_survey(after))

    @given(
        moves=st.lists(
            st.tuples(entries, st.sampled_from(PATHS), st.sampled_from(MOVED_PATHS)),
            max_size=8,
        )
    )
    def test_versions_of_a_name_moved_to_new_files_keep_their_digest(
        self, *, moves: list[tuple[Entry, str, str]]
    ) -> None:
        before = group_by_path((source, entry) for entry, source, _ in moves)
        after = group_by_path((target, entry) for entry, _, target in moves)

        assert_only_moved_pairs(create_survey(before), create_survey(after))

    @given(tree=filled_files, data=st.data())
    def test_one_new_digest_under_the_same_name_is_one_changed_pair(
        self, *, tree: Files, data: st.DataObject
    ) -> None:
        before = create_survey(tree)
        old = data.draw(st.sampled_from(before.definitions))
        index = before.definitions.index(old)
        new = Definition(path=old.path, name=old.name, digest='edited')
        edited = [*before.definitions[:index], new, *before.definitions[index + 1 :]]

        report = compare_definitions(before, DefinitionSurvey(definitions=edited))

        [pair] = report.changed
        assert pair == DefinitionPair(before=old, after=new)
        assert not report.moved
        assert not report.gone
        assert not report.new
        assert not report.only_moved

    @given(tree=files, paths=two_paths)
    def test_one_gone_and_one_new_of_a_name_in_other_files_are_one_changed_pair(
        self, *, tree: Files, paths: list[str]
    ) -> None:
        source, target = paths
        before = create_survey(add_entries(tree, source, [('renewed', 'd1')]))
        after = create_survey(add_entries(tree, target, [('renewed', 'd2')]))

        report = compare_definitions(before, after)

        old = Definition(path=source, name='renewed', digest='d1')
        new = Definition(path=target, name='renewed', digest='d2')
        [pair] = report.changed
        assert pair == DefinitionPair(before=old, after=new)
        assert not report.moved
        assert not report.gone
        assert not report.new

    @given(
        tree=files,
        paths=two_paths,
        counts=st.sampled_from(((1, 2), (2, 1), (2, 2), (1, 3))),
    )
    def test_a_name_with_several_candidates_stays_gone_and_new(
        self, *, tree: Files, paths: list[str], counts: tuple[int, int]
    ) -> None:
        source, target = paths
        removed = [('renewed', f'old{number}') for number in range(counts[0])]
        added = [('renewed', f'new{number}') for number in range(counts[1])]
        before = create_survey(add_entries(tree, source, removed))
        after = create_survey(add_entries(tree, target, added))

        report = compare_definitions(before, after)

        assert not report.changed
        assert Counter(item.digest for item in report.gone) == Counter(
            digest for _, digest in removed
        )
        assert Counter(item.digest for item in report.new) == Counter(digest for _, digest in added)

    @given(tree=files, paths=two_paths)
    def test_path_and_name_match_before_digest(self, *, tree: Files, paths: list[str]) -> None:
        first, second = paths
        one, other = ('swapped', 'd1'), ('swapped', 'd2')
        before = add_entries(add_entries(tree, first, [one]), second, [other])
        after = add_entries(add_entries(tree, first, [other]), second, [one])

        report = compare_definitions(create_survey(before), create_survey(after))

        assert Counter(pair.before.path for pair in report.changed) == Counter(paths)
        assert not report.moved

    @given(tree=files, path=st.sampled_from(PATHS))
    def test_an_added_definition_is_new_and_a_removed_one_is_gone(
        self, *, tree: Files, path: str
    ) -> None:
        smaller = create_survey(tree)
        larger = create_survey(add_entries(tree, path, [('added', 'd1')]))
        added = Definition(path=path, name='added', digest='d1')

        grown = compare_definitions(smaller, larger)
        shrunk = compare_definitions(larger, smaller)

        [arrived] = grown.new
        assert arrived == added
        assert not grown.only_moved
        [left] = shrunk.gone
        assert left == added
        assert not shrunk.only_moved


class TestUnparsedPaths:
    @given(before=surveys, after=surveys)
    @example(before=DefinitionSurvey(unparsed=['broken.py']), after=DefinitionSurvey()).via(
        'a file that did not parse is gone from the later survey'
    )
    def test_every_path_that_did_not_parse_is_named_once_in_order(
        self, *, before: DefinitionSurvey, after: DefinitionSurvey
    ) -> None:
        report = compare_definitions(before, after)

        expected = set(before.unparsed).union(after.unparsed)
        assert Counter(report.unparsed) == Counter(expected)
        unordered = {
            (first, second) for first, second in pairwise(report.unparsed) if first > second
        }
        assert not unordered
        assert not (expected and report.only_moved)
