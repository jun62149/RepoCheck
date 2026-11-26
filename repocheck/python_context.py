import ast
import io
import re
import tokenize
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Callable, Literal

from .rules import CREDENTIAL_NAME, CredentialSeverity, credential_severity


MAX_CONTEXT_CHARS = 192 * 1024
MOCK_NAME = re.compile(r"(?:fake|mock|dummy|missing|nonexistent)(?:_|$)")
DOCSTRING_SCOPES = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
PathContext = Literal["documentation", "usage", "test_fixture"]


@dataclass
class PythonContext:
    credentials: dict[int, list[CredentialSeverity]] = field(default_factory=lambda: defaultdict(list))
    informational: dict[int, list[tuple[int, int, PathContext]]] = field(default_factory=lambda: defaultdict(list))

    def path_context(self, line: int, column: int) -> PathContext | None:
        return next((kind for start, end, kind in self.informational.get(line, ())
                     if start <= column < end), None)


def _literal(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _literal(node.slice)
    return None


def _values(node: ast.AST):
    if isinstance(node, ast.Assign):
        for target in node.targets:
            yield _name(target), node.value
    elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
        yield _name(node.target), node.value
    elif isinstance(node, ast.Dict):
        for key, value in zip(node.keys, node.values, strict=True):
            yield _literal(key), value
    elif isinstance(node, ast.keyword):
        yield node.arg, node.value


def _mock_paths(function: ast.FunctionDef | ast.AsyncFunctionDef, check_deadline: Callable[[], None]):
    # Require a named fake value used only as the replacement in pytest monkeypatch calls.
    reads: Counter[str] = Counter()
    mocked: Counter[str] = Counter()
    for index, node in enumerate(ast.walk(function)):
        if index % 256 == 0:
            check_deadline()
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            reads[node.id] += 1
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and _name(node.func.value) == "monkeypatch" and node.func.attr in {"setattr", "setenv", "setitem"}
                and node.args and isinstance(node.args[-1], ast.Name)):
            mocked[node.args[-1].id] += 1
    for statement in function.body:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            continue
        target = statement.targets[0]
        if not isinstance(target, ast.Name) or not MOCK_NAME.match(target.id) or not mocked[target.id]:
            continue
        if reads[target.id] != mocked[target.id]:
            continue
        value = statement.value
        if (isinstance(value, ast.Call) and _name(value.func) in {"Path", "PurePath", "PureWindowsPath", "PurePosixPath"}
                and len(value.args) == 1 and not value.keywords):
            value = value.args[0]
        if _literal(value) is not None:
            yield value


def inspect_python(text: str, lines: list[str], is_test: bool,
                   check_deadline: Callable[[], None]) -> PythonContext | None:
    if len(text) > MAX_CONTEXT_CHARS or "\r" in text:
        return None
    context = PythonContext()

    def column(line: int, offset: int) -> int:
        source = lines[line - 1]
        # AST columns are UTF-8 byte offsets. Text rules and tokenize use character offsets.
        return offset if source.isascii() else len(source.encode("utf-8")[:offset].decode("utf-8"))

    def mark(node: ast.expr, kind: PathContext) -> None:
        start_line, end_line = node.lineno, node.end_lineno or node.lineno
        start = column(start_line, node.col_offset)
        end = column(end_line, node.end_col_offset or 0)
        for number in range(start_line, end_line + 1):
            context.informational[number].append((
                start if number == start_line else 0, end if number == end_line else len(lines[number - 1]), kind,
            ))

    try:
        check_deadline()
        tree = ast.parse(text, filename="<repository-blob>")
        check_deadline()
        for index, token in enumerate(tokenize.generate_tokens(io.StringIO(text).readline)):
            if index % 256 == 0:
                check_deadline()
            if token.type == tokenize.COMMENT:
                context.informational[token.start[0]].append((token.start[1], token.end[1], "documentation"))
        for index, node in enumerate(ast.walk(tree)):
            if index % 256 == 0:
                check_deadline()
            if isinstance(node, DOCSTRING_SCOPES) and node.body and isinstance(node.body[0], ast.Expr):
                docstring = node.body[0].value
                if _literal(docstring) is not None:
                    mark(docstring, "documentation")
            if isinstance(node, ast.Call):
                function = _name(node.func)
                options = {"description", "epilog", "usage"} if function == "ArgumentParser" else (
                    {"help"} if function == "add_argument" else set()
                )
                for keyword in node.keywords:
                    if keyword.arg in options and _literal(keyword.value) is not None:
                        mark(keyword.value, "usage")
            if is_test and isinstance(node, FUNCTIONS) and node.name.startswith("test_"):
                for value in _mock_paths(node, check_deadline):
                    mark(value, "test_fixture")
            for name, value in _values(node):
                if name and CREDENTIAL_NAME.fullmatch(name) and (literal := _literal(value)) is not None:
                    if severity := credential_severity(literal):
                        context.credentials[value.lineno].append(severity)
    except (SyntaxError, tokenize.TokenError, ValueError, RecursionError):
        return None
    return context
