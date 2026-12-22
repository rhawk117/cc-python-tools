"""Records for module state, comments, exceptions and asyncio."""

from typing import Literal

from pydantic import BaseModel

type DocstringOwner = Literal['module', 'class', 'function']
type ExceptionBaseName = Literal['Exception', 'BaseException', 'bare']


class MutableModuleGlobal(BaseModel, frozen=True):
    name: str
    kind: Literal['mutable_module_global'] = 'mutable_module_global'


class GlobalStatement(BaseModel, frozen=True):
    kind: Literal['global_statement'] = 'global_statement'


class ModuleLevelCall(BaseModel, frozen=True):
    call: str
    kind: Literal['module_level_call'] = 'module_level_call'


class SysPathMutation(BaseModel, frozen=True):
    kind: Literal['sys_path_mutation'] = 'sys_path_mutation'


class OsEnviron(BaseModel, frozen=True):
    kind: Literal['os_environ'] = 'os_environ'


class LambdaInCollection(BaseModel, frozen=True):
    kind: Literal['lambda_in_collection'] = 'lambda_in_collection'


class Comment(BaseModel, frozen=True):
    text: str
    kind: Literal['comment'] = 'comment'


class Docstring(BaseModel, frozen=True):
    owner: DocstringOwner
    kind: Literal['docstring'] = 'docstring'


class TryBlock(BaseModel, frozen=True):
    handlers: int
    statements_in_try: int
    caught: tuple[str, ...]
    kind: Literal['try_block'] = 'try_block'


class ExceptionBaseHandler(BaseModel, frozen=True):
    caught: ExceptionBaseName
    kind: Literal['exception_base_handler'] = 'exception_base_handler'


class RaiseWithoutCause(BaseModel, frozen=True):
    kind: Literal['raise_without_cause'] = 'raise_without_cause'


class AsyncioGather(BaseModel, frozen=True):
    kind: Literal['asyncio_gather'] = 'asyncio_gather'


class AsyncioToThread(BaseModel, frozen=True):
    kind: Literal['asyncio_to_thread'] = 'asyncio_to_thread'
