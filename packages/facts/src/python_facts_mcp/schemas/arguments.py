"""The tool argument types, with the descriptions, defaults and limits a client is shown."""

from typing import Annotated

from pydantic import Field, StringConstraints

from python_facts_mcp.schemas.result_size import DEFAULT_BUDGET, MINIMUM_BUDGET, Detail

DEFAULT_DETAIL = Detail.SUMMARY
DEFAULT_OUTPUT_BUDGET = DEFAULT_BUDGET
NOT_GIVEN = ''

ProjectPath = Annotated[str, StringConstraints(pattern=r'^[^\x00]+$')]
ProjectPaths = Annotated[
    tuple[ProjectPath, ...],
    Field(
        min_length=1,
        description=(
            'Python files or directories inside the project, relative to its root;'
            ' a directory stands for every Python file under it.'
        ),
    ),
]
FunctionShapes = Annotated[
    bool,
    Field(
        description=(
            'Also report one function_shape fact per function (parameters, statements,'
            ' nesting depth). Most of the output when on, so ask for it per module.'
        )
    ),
]
DetailLevel = Annotated[
    Detail,
    Field(
        description=(
            'How much of the report to return: full is every fact or reference for the'
            ' requested paths, summary is the totals and the highest-ranked modules, counts is'
            ' the totals only. A response that does not fit the budget steps down from full to'
            ' summary to counts.'
        )
    ),
]
Budget = Annotated[
    int,
    Field(
        ge=MINIMUM_BUDGET,
        description=(
            f'Estimated response size in tokens, at least {MINIMUM_BUDGET}. The tool steps'
            ' down to a smaller detail level to stay within it.'
        ),
    ),
]
SymbolReference = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
    Field(
        description=(
            'One symbol to list every reference of, as a bare name or module.name;'
            ' leave out for the per-module summary.'
        )
    ),
]
DocumentPath = Annotated[
    str,
    StringConstraints(pattern=r'^[^\x00]*$'),
    Field(
        description=(
            'A Markdown file inside the project, relative to its root. Empty means not given.'
        )
    ),
]
DocumentText = Annotated[
    str,
    Field(
        description=(
            'The Markdown to check, verbatim, when it is not a file in the project.'
            ' Empty means not given.'
        )
    ),
]
