from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.services.findings.instructions import anchor_rule_glob, split_globs

plain_globs = st.lists(st.text(alphabet='abc*/._', min_size=1), min_size=1, max_size=4)
glob_names = st.text(alphabet='abc*._', min_size=1)


class TestGlobSplitting:
    @given(patterns=plain_globs)
    def test_a_comma_string_splits_like_the_list_it_joins(self, *, patterns: list[str]) -> None:
        assert split_globs(','.join(patterns)) == split_globs(patterns)

    def test_a_brace_list_is_not_split_at_its_commas(self) -> None:
        assert set(split_globs('**/*.{ts,tsx}, docs/*.md')) == {
            '**/*.ts',
            '**/*.tsx',
            'docs/*.md',
        }

    def test_an_unclosed_brace_is_kept_as_written(self) -> None:
        [pattern] = split_globs('src/{cart')
        assert pattern == 'src/{cart'


class TestRuleGlobAnchoring:
    @given(name=glob_names)
    def test_a_pattern_without_a_slash_matches_at_any_depth(self, *, name: str) -> None:
        assert anchor_rule_glob(name) == f'**/{name}'

    @given(pattern=st.lists(glob_names, min_size=1, max_size=3).map('/'.join))
    def test_a_leading_slash_anchors_to_the_rule_folder(self, *, pattern: str) -> None:
        assert anchor_rule_glob(f'/{pattern}') == pattern
