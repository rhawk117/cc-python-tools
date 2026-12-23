from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.services.plans.definitions import (
    DefinitionPair,
    compare_definitions,
    survey_definitions,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from worker_orchestration.schemas.baseline import DefinitionSurvey


@dataclass(slots=True, kw_only=True, frozen=True)
class Shape:
    plain: str
    reformatted: str

    def format_plain(self, *, name: str, value: int) -> str:
        return self.plain.format(name=name, value=value)

    def format_reformatted(self, *, name: str, value: int) -> str:
        return self.reformatted.format(name=name, value=value)


@dataclass(slots=True, kw_only=True, frozen=True)
class Statement:
    name: str
    shape: Shape
    value: int

    @property
    def plain(self) -> str:
        return self.shape.format_plain(name=self.name, value=self.value)

    @property
    def reformatted(self) -> str:
        return self.shape.format_reformatted(name=self.name, value=self.value)


@dataclass(slots=True, kw_only=True, frozen=True)
class NameCase:
    source: str
    name: str


SHAPES = (
    Shape(
        plain='def {name}():\n    return {value}\n',
        reformatted='def {name}(  ):  return (  {value}  )  # note\n',
    ),
    Shape(
        plain='async def {name}():\n    return {value}\n',
        reformatted='async def {name}():\n    # note\n\n    return  {value}\n',
    ),
    Shape(
        plain='class {name}:\n    size = {value}\n',
        reformatted='class {name} :  # note\n        size={value}\n',
    ),
    Shape(plain='{name} = {value}\n', reformatted='{name}=(\n    {value}  # note\n)\n'),
)
NAME_CASES = (
    NameCase(source='a = b = 1\n', name='a,b'),
    NameCase(source='a, (b, *c) = d\n', name='a,b,c'),
    NameCase(source='[a, b] = c\n', name='a,b'),
    NameCase(source='a.b = 1\n', name='a.b'),
    NameCase(source='a: int = 1\n', name='a'),
    NameCase(source='a += 1\n', name='a'),
    NameCase(source='type Alias = int\n', name='Alias'),
    NameCase(source='print()\n', name='expr'),
    NameCase(source='if a:\n    pass\n', name='if'),
)
PATHS = ('a.py', 'pkg/b.py')

statements = st.builds(
    Statement,
    name=st.sampled_from(('load', 'save', 'Store')),
    shape=st.sampled_from(SHAPES),
    value=st.integers(min_value=0, max_value=9),
)
modules = st.lists(statements, min_size=1, max_size=4)
trees = st.dictionaries(st.sampled_from(PATHS), modules, min_size=1)


def render_plain(body: Sequence[Statement]) -> str:
    return ''.join(statement.plain for statement in body)


def survey_sources(sources: Mapping[str, str | bytes]) -> DefinitionSurvey:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for relative, source in sources.items():
            path = root.joinpath(relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            content = source.encode() if isinstance(source, str) else source
            path.write_bytes(content)

        return survey_definitions(root, map(Path, sources))


class TestSurveyDefinitions:
    @given(
        tree=trees,
        header=st.sampled_from(('', '"""Module docstring."""\n', '# comment\n\n')),
        imports=st.sampled_from(('', 'import os\n', 'from pathlib import Path\n\n\n')),
        separator=st.sampled_from(('', '\n\n', '# between\n', 'import sys\n')),
    )
    def test_formatting_comments_imports_and_module_docstrings_change_nothing(
        self, *, tree: dict[str, list[Statement]], header: str, imports: str, separator: str
    ) -> None:
        plain = {path: render_plain(body) for path, body in tree.items()}
        noisy = {
            path: header + imports + separator.join(statement.reformatted for statement in body)
            for path, body in tree.items()
        }

        before = survey_sources(plain)
        after = survey_sources(noisy)

        assert after == before
        assert Counter((item.path, item.name) for item in before.definitions) == Counter(
            (path, statement.name) for path, body in tree.items() for statement in body
        )

    @given(body=modules, data=st.data())
    def test_a_changed_body_is_one_changed_pair_in_order_among_repeated_names(
        self, *, body: list[Statement], data: st.DataObject
    ) -> None:
        index = data.draw(st.integers(min_value=0, max_value=len(body) - 1))
        old = body[index]
        edited = Statement(name=old.name, shape=old.shape, value=old.value + 10)
        before = survey_sources({'a.py': render_plain(body)})
        after = survey_sources({'a.py': render_plain([*body[:index], edited, *body[index + 1 :]])})

        report = compare_definitions(before, after)

        pair = DefinitionPair(before=before.definitions[index], after=after.definitions[index])
        [changed] = report.changed
        assert changed == pair
        assert not report.moved
        assert not report.gone
        assert not report.new

    @given(
        values=st.lists(st.integers(), min_size=2, max_size=5, unique=True),
        shape=st.sampled_from(SHAPES),
    )
    def test_repeated_names_in_one_file_pair_by_position(
        self, *, values: list[int], shape: Shape
    ) -> None:
        body = [Statement(name='load', shape=shape, value=abs(value)) for value in values]
        rotated = [*body[1:], body[0]]
        before = survey_sources({'a.py': render_plain(body)})
        after = survey_sources({'a.py': render_plain(rotated)})

        report = compare_definitions(before, after)

        positional = zip(before.definitions, after.definitions, strict=True)
        assert Counter(report.changed) == Counter(
            DefinitionPair(before=old, after=new)
            for old, new in positional
            if old.digest != new.digest
        )
        assert not report.moved

    @given(
        body=modules,
        broken=st.sampled_from((b'def (:\n', b'a = = 1\n', b'a = 1\x00\n', b'\xff\xfe = 1\n')),
        broken_path=st.sampled_from(('broken.py', 'pkg/deep/broken.py')),
    )
    def test_a_file_that_does_not_parse_is_named(
        self, *, body: list[Statement], broken: bytes, broken_path: str
    ) -> None:
        source = render_plain(body)
        before = survey_sources({'a.py': source})
        after = survey_sources({broken_path: broken, 'a.py': source})

        report = compare_definitions(before, after)

        [surveyed] = after.unparsed
        assert surveyed == broken_path
        assert after.definitions == before.definitions
        [named] = report.unparsed
        assert named == broken_path
        assert not report.only_moved

    @given(case=st.sampled_from(NAME_CASES))
    def test_a_statement_is_named_by_what_it_binds_or_its_kind(self, *, case: NameCase) -> None:
        survey = survey_sources({'a.py': case.source})

        [definition] = survey.definitions
        assert definition.name == case.name
