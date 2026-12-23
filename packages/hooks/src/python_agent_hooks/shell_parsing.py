"""Split a shell command line into the simple commands it runs."""

import re
import shlex
from dataclasses import dataclass, field
from itertools import chain, takewhile
from types import MappingProxyType
from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

type SimpleCommand = tuple[str, ...]

PUNCTUATION = '();<>|&'
QUOTABLE = f'{PUNCTUATION}\n'
STAND_INS = ''.join(map(chr, range(0xE000, 0xE000 + len(QUOTABLE))))
MASK = MappingProxyType(str.maketrans(QUOTABLE, STAND_INS))
UNMASK = MappingProxyType(str.maketrans(STAND_INS, QUOTABLE))
PAREN_DEPTH = MappingProxyType({'(': 1, ')': -1})
HEREDOC = re.compile(r"""(?<!<)<<-?[ \t]*(['"]?)(\w+)\1([^\n]*)\n(?:[^\n]*\n)*?\t*\2(?![^\n])""")
CODE_LEXEME = re.compile(
    r"""(?P<ignored>\\\n|(?<![^\s;&|()<>])(?:#[^\n]*|\d+(?=[<>])))|(?P<literal>'[^']*'|\\.)"""
    r"""|(?P<backtick>`(?:\\[\s\S]|[^`\\])*`)|[\s\S]"""
)
QUOTED_LEXEME = re.compile(
    r"""(?P<ignored>\\\n)|(?P<substitution>\$\()|(?P<backtick>`(?:\\[\s\S]|[^`\\])*`)"""
    r"""|\\.|[\s\S]"""
)
BACKTICK_ESCAPE = re.compile(r'\\([\\`$])')
ASSIGNMENT = re.compile(r'[A-Za-z_]\w*=')
DURATION = re.compile(r'\d+(\.\d+)?[smhd]?')
WRAPPER_WORDS = frozenset({'command', 'env', 'exec', 'nice', 'nohup', 'sudo', 'time', 'timeout'})
KEYWORDS = frozenset({'!', '{', 'do', 'elif', 'else', 'if', 'then', 'until', 'while'})
WRAPPER_VALUE_OPTIONS = frozenset({'-g', '-u'})
LOOKUPS = frozenset({('command', '-v'), ('command', '-V')})
SHELL_NAMES = frozenset({'sh', 'bash', 'dash', 'zsh'})
XARGS_VALUE_OPTIONS = frozenset({'-E', '-I', '-L', '-P', '-a', '-d', '-n', '-s'})
FIND_ACTIONS = frozenset({'-exec', '-execdir', '-ok', '-okdir'})
FIND_TERMINATORS = frozenset({';', '+'})


class UnreadableCommandError(PythonAgentToolsError):
    def __init__(self, *, reason: str) -> None:
        self.reason = reason
        super().__init__(f'cannot read the shell command: {reason}')


@dataclass(slots=True, kw_only=True, frozen=True)
class ScriptScanner:
    source: str
    substitutions: list[str] = field(default_factory=list)

    def scan_code(self, start: int, *, closer: str) -> tuple[str, int]:
        pieces: list[str] = []
        position = start
        depth = 0
        while (match := CODE_LEXEME.match(self.source, position)) and (
            depth or match.group() != closer
        ):
            depth += PAREN_DEPTH.get(match.group(), 0)
            piece, position = self.read_code(match)
            pieces.append(piece)

        if closer and not match:
            raise UnreadableCommandError(reason='unclosed substitution')

        end = match.end() if match else position
        return ''.join(pieces), end

    def scan_quoted(self, start: int) -> tuple[str, int]:
        pieces: list[str] = []
        position = start
        while (match := QUOTED_LEXEME.match(self.source, position)) and match.group() != '"':
            piece, position = self.read_quoted(match)
            pieces.append(piece)

        if not match:
            raise UnreadableCommandError(reason='unclosed double quote')

        return ''.join(pieces), match.end()

    def read_code(self, match: re.Match[str]) -> tuple[str, int]:
        lexeme, end = match.group(), match.end()
        if match.lastgroup == 'ignored':
            return '', end

        if match.lastgroup == 'literal':
            return lexeme.translate(MASK), end

        if match.lastgroup == 'backtick' or lexeme == '`':
            return self.read_backtick(lexeme), end

        if lexeme == '"':
            quoted, end = self.scan_quoted(end)
            return f'"{quoted}"', end

        return lexeme, end

    def read_quoted(self, match: re.Match[str]) -> tuple[str, int]:
        lexeme, end = match.group(), match.end()
        if match.lastgroup == 'ignored':
            return '', end

        if match.lastgroup == 'backtick' or lexeme == '`':
            return self.read_backtick(lexeme), end

        if match.lastgroup == 'substitution':
            script, end = self.scan_code(end, closer=')')
            self.substitutions.append(script)
            return '$', end

        return lexeme.translate(MASK), end

    def read_backtick(self, lexeme: str) -> str:
        if lexeme == '`':
            raise UnreadableCommandError(reason='unclosed backtick')

        body = BACKTICK_ESCAPE.sub(r'\1', lexeme[1:-1])
        inner = ScriptScanner(source=body, substitutions=self.substitutions)
        script, _ = inner.scan_code(0, closer='')
        self.substitutions.append(script)
        return '$'


def read_scripts(command: str) -> tuple[str, ...]:
    scanner = ScriptScanner(source=HEREDOC.sub(r'<< \2\3', command))
    script, _ = scanner.scan_code(0, closer='')
    return script, *scanner.substitutions


def split_tokens(script: str) -> list[str]:
    lexer = shlex.shlex(script.replace('\n', ';'), posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace_split = True
    lexer.commenters = ''
    try:
        return list(lexer)
    except ValueError as error:
        raise UnreadableCommandError(reason=str(error)) from error


def is_operator(token: str) -> bool:
    return bool(token) and set(token) <= set(PUNCTUATION)


def is_redirect(token: str) -> bool:
    return is_operator(token) and not token.endswith('(') and ('<' in token or '>' in token)


def is_separator(token: str) -> bool:
    return is_operator(token) and not is_redirect(token)


def group_segments(tokens: Iterable[str]) -> Iterator[SimpleCommand]:
    segment: list[str] = []
    skip_target = False
    for token in tokens:
        if skip_target:
            skip_target = False
            continue

        if is_redirect(token):
            skip_target = True
            continue

        if is_separator(token):
            yield tuple(segment)
            segment = []
            continue

        segment.append(token.translate(UNMASK))
    yield tuple(segment)


def is_prefix_word(word: str, *, before: str) -> bool:
    return (
        before in WRAPPER_VALUE_OPTIONS
        or word in WRAPPER_WORDS
        or word in KEYWORDS
        or word.startswith('-')
        or ASSIGNMENT.match(word) is not None
        or DURATION.fullmatch(word) is not None
    )


def command_words(segment: SimpleCommand) -> SimpleCommand:
    if segment[:2] in LOOKUPS:
        return ()

    previous = ('', *segment)
    starts = (
        index
        for index, (word, before) in enumerate(zip(segment, previous, strict=False))
        if not is_prefix_word(word, before=before)
    )
    return segment[next(starts, len(segment)) :]


def is_script_option(arg: str) -> bool:
    return arg.startswith('-') and not arg.startswith('--') and arg.endswith('c')


def shell_script(args: SimpleCommand) -> str | None:
    scripts = (args[index + 1] for index, arg in enumerate(args[:-1]) if is_script_option(arg))
    return next(scripts, None)


def command_script(words: SimpleCommand) -> str | None:
    program, args = words[0], words[1:]
    if program == 'eval':
        return ' '.join(args)

    if program in SHELL_NAMES:
        return shell_script(args)

    return None


def xargs_operand(args: SimpleCommand) -> SimpleCommand:
    previous = ('', *args)
    starts = (
        index
        for index, (word, before) in enumerate(zip(args, previous, strict=False))
        if not word.startswith('-') and before not in XARGS_VALUE_OPTIONS
    )
    return args[next(starts, len(args)) :]


def is_find_operand(word: str) -> bool:
    return word not in FIND_TERMINATORS


def find_operands(args: SimpleCommand) -> Iterator[SimpleCommand]:
    for index, arg in enumerate(args):
        if arg in FIND_ACTIONS:
            yield tuple(takewhile(is_find_operand, args[index + 1 :]))


def operand_commands(words: SimpleCommand) -> Iterable[SimpleCommand]:
    program, args = words[0], words[1:]
    if program == 'xargs':
        return (xargs_operand(args),)

    if program == 'find':
        return find_operands(args)

    return ()


def run_commands(segment: SimpleCommand) -> Iterator[SimpleCommand]:
    words = command_words(segment)
    if not words:
        return

    yield words
    yield from chain.from_iterable(map(run_commands, operand_commands(words)))
    if script := command_script(words):
        yield from simple_commands(script)


def simple_commands(command: str) -> Iterator[SimpleCommand]:
    tokens = map(split_tokens, read_scripts(command))
    segments = chain.from_iterable(map(group_segments, tokens))
    yield from chain.from_iterable(map(run_commands, segments))


def parse_shell_commands(command: str) -> tuple[SimpleCommand, ...]:
    try:
        return tuple(simple_commands(command))
    except UnreadableCommandError:
        return ()
