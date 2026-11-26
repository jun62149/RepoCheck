import ast
import io
import re
import tokenize
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Callable

from .models import FindingContext
from .rules import CREDENTIAL_NAME, SYNTHETIC_MARKER, TEMPLATE_INSTRUCTION, CredentialSeverity, credential_severity


MAX_CONTEXT_CHARS = 192 * 1024
MOCK_NAME = re.compile(r"(?:fake|mock|dummy|missing|nonexistent)(?:_|$)")
DOCSTRING_SCOPES = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
PEM_HEADER = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")
FIXTURE_FILE = re.compile(r"[\w.@/-]+\.(?:py|js|ts|json|ya?ml|toml|ini|md|txt|cfg|sh|env)")
REJECTION_TEST = re.compile(r"(?:^|_)(?:bad|invalid|reject|rejected|escape|traversal)(?:_|$)")


@dataclass
class PythonContext:
    credentials: dict[int, list[tuple[CredentialSeverity, int, str]]] = field(default_factory=lambda: defaultdict(list))
    path_spans: dict[int, list[tuple[int, int, FindingContext]]] = field(default_factory=lambda: defaultdict(list))
    credential_spans: dict[int, list[tuple[int, int, FindingContext]]] = field(default_factory=lambda: defaultdict(list))
    pem_spans: dict[int, list[tuple[int, int, FindingContext]]] = field(default_factory=lambda: defaultdict(list))

    def path_context(self, line: int, column: int) -> FindingContext | None:
        return next((kind for start, end, kind in self.path_spans.get(line, ())
                     if start <= column < end), None)

    def credential_context(self, line: int, column: int, *, pem: bool = False) -> FindingContext | None:
        spans = self.pem_spans if pem else self.credential_spans
        return next((kind for start, end, kind in spans.get(line, ())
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


def _walk(tree: ast.AST, check_deadline: Callable[[], None]):
    for index, node in enumerate(ast.walk(tree)):
        if index % 256 == 0:
            check_deadline()
        yield node


def _dotted(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ""


def _pytest_fixture(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(_dotted(decorator.func if isinstance(decorator, ast.Call) else decorator) == "pytest.fixture"
               for decorator in function.decorator_list)


def _fixture_sources(mapping: ast.AST, check_deadline: Callable[[], None]):
    if not isinstance(mapping, ast.Dict):
        return
    for key, value in zip(mapping.keys, mapping.values, strict=True):
        name = _literal(key)
        if not name or not (FIXTURE_FILE.fullmatch(name) or name == ".env" or name.startswith(".env.")):
            continue
        serialized = isinstance(value, ast.Call) and _dotted(value.func) == "json.dumps"
        for node in _walk(value, check_deadline):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and (serialized or "\n" in node.value or "=" in node.value or node.value.startswith("#"))):
                yield node


def _writes_fixture(scope: ast.Module | ast.FunctionDef | ast.AsyncFunctionDef,
                    check_deadline: Callable[[], None]):
    # Connect dict entries to the text/bytes operand of an actual fixture writer.
    written: set[str] = set()
    for node in _walk(scope, check_deadline):
        if not (isinstance(node, ast.For) and isinstance(node.iter, ast.Call)
                and isinstance(node.iter.func, ast.Attribute) and node.iter.func.attr == "items"
                and isinstance(node.iter.func.value, ast.Name) and isinstance(node.target, ast.Tuple)
                and len(node.target.elts) == 2 and isinstance(node.target.elts[1], ast.Name)):
            continue
        value = node.target.elts[1].id
        for operation in _walk(node, check_deadline):
            if (isinstance(operation, ast.Call) and _name(operation.func) in {"write_bytes", "write_text"}
                    and operation.args and any(isinstance(item, ast.Name) and item.id == value
                                               for item in _walk(operation.args[0], check_deadline))):
                written.add(node.iter.func.value.id)
                break
    for statement in scope.body:
        if isinstance(statement, ast.Assign) and any(isinstance(t, ast.Name) and t.id in written for t in statement.targets):
            yield from _fixture_sources(statement.value, check_deadline)


def _negative_data(function: ast.FunctionDef | ast.AsyncFunctionDef, check_deadline: Callable[[], None]):
    if REJECTION_TEST.search(function.name) and any(
        isinstance(node, ast.Assert) and isinstance(node.test, ast.Compare)
        and any(isinstance(value, ast.Constant) and type(value.value) is int and 400 <= value.value < 500
                for value in node.test.comparators)
        for node in _walk(function, check_deadline)
    ):
        for decorator in function.decorator_list:
            if (isinstance(decorator, ast.Call) and _dotted(decorator.func) == "pytest.mark.parametrize"
                    and len(decorator.args) >= 2):
                for node in _walk(decorator.args[1], check_deadline):
                    if _literal(node) is not None:
                        yield node
    for node in _walk(function, check_deadline):
        if not isinstance(node, ast.With) or not any(
            isinstance(item.context_expr, ast.Call) and _dotted(item.context_expr.func) == "pytest.raises"
            and item.context_expr.args
            and _name(item.context_expr.args[0]) in {"BadRequest", "ValueError", "ValidationError", "UnsafePathError"}
            for item in node.items
        ):
            continue
        for statement in node.body:
            if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
                continue
            call = statement.value
            if re.match(r"(?:safe|validate|sanitize|reject)_", _name(call.func) or ""):
                yield from (argument for argument in call.args if _literal(argument) is not None)


def _windows_default(node: ast.If, check_deadline: Callable[[], None]):
    test = node.test
    if not (isinstance(test, ast.Compare) and _dotted(test.left) == "os.name"
            and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq) and _literal(test.comparators[0]) == "nt"):
        return
    for statement in node.body:
        for item in _walk(statement, check_deadline):
            if (isinstance(item, ast.Call) and _dotted(item.func) == "os.environ.get" and len(item.args) == 2
                    and _literal(item.args[0]) == "SystemRoot"
                    and (_literal(item.args[1]) or "").lower().replace("/", "\\") == r"c:\windows"):
                yield item.args[1]


def _mock_paths(function: ast.FunctionDef | ast.AsyncFunctionDef, check_deadline: Callable[[], None]):
    # Require a named fake value used only as the replacement in pytest monkeypatch calls.
    reads: Counter[str] = Counter()
    mocked: Counter[str] = Counter()
    for node in _walk(function, check_deadline):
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

    def mark(node: ast.expr, kind: FindingContext, *, credential: bool = False, pem: bool = False) -> None:
        start_line, end_line = node.lineno, node.end_lineno or node.lineno
        start = column(start_line, node.col_offset)
        end = column(end_line, node.end_col_offset or 0)
        for number in range(start_line, end_line + 1):
            spans = context.pem_spans if pem else context.credential_spans if credential else context.path_spans
            spans[number].append((
                start if number == start_line else 0, end if number == end_line else len(lines[number - 1]), kind,
            ))

    def artificial(value: ast.AST, *, allow_pem_marker: bool = False, kind: FindingContext = "synthetic_test") -> None:
        for node in _walk(value, check_deadline):
            if not isinstance(node, ast.Constant):
                continue
            literal = node.value.decode("ascii", errors="ignore") if isinstance(node.value, bytes) else node.value
            if isinstance(literal, str):
                if SYNTHETIC_MARKER.search(literal):
                    mark(node, kind, credential=True)
                if allow_pem_marker and node is value and PEM_HEADER.fullmatch(literal.strip()):
                    mark(node, kind, pem=True)

    try:
        check_deadline()
        tree = ast.parse(text, filename="<repository-blob>")
        check_deadline()
        test_module = is_test and any(isinstance(node, FUNCTIONS) and (
            node.name.startswith("test_") or _pytest_fixture(node)) for node in tree.body)
        module_doc = ast.get_docstring(tree, clean=False) or ""
        if re.search(r"\bsynthetic\b", module_doc, re.I) and any(
            isinstance(node, ast.Call) and _name(node.func) == "TemporaryDirectory" for node in _walk(tree, check_deadline)
        ):
            for value in _writes_fixture(tree, check_deadline):
                mark(value, "test_fixture")
                artificial(value)
        if test_module:
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    artificial(node.value)
        for index, token in enumerate(tokenize.generate_tokens(io.StringIO(text).readline)):
            if index % 256 == 0:
                check_deadline()
            if token.type == tokenize.COMMENT:
                context.path_spans[token.start[0]].append((token.start[1], token.end[1], "documentation"))
        for node in _walk(tree, check_deadline):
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
                if function == "open" and node.args and _literal(node.args[0]) is not None:
                    mark(node.args[0], "runtime")
                if (_dotted(node.func) == "re.compile" and node.args and (pattern := _literal(node.args[0]))
                        and re.search(r"\[[^\]]+\]|\\[dwbs]|\(\?", pattern)):
                    artificial(node.args[0], kind="rule_definition")
                if function == "replace" and len(node.args) == 2 and all(isinstance(arg, ast.Constant) for arg in node.args):
                    original, sentinel = (arg.value for arg in node.args)
                    if isinstance(original, bytes):
                        original = original.decode("ascii", errors="ignore")
                    if (sentinel in ("PLACEHOLDER", b"PLACEHOLDER") and isinstance(original, str)
                            and TEMPLATE_INSTRUCTION.fullmatch(original)):
                        mark(node.args[0], "rule_definition", credential=True)
                if test_module and _dotted(node.func) == "pytest.param" and node.args and re.fullmatch(
                    r"SEC\d{3}", _literal(node.args[0]) or ""
                ):
                    for value in node.args[1:]:
                        artificial(value, allow_pem_marker=True)
            if isinstance(node, ast.If):
                for value in _windows_default(node, check_deadline):
                    mark(value, "platform_fallback")
            if test_module and isinstance(node, FUNCTIONS) and _pytest_fixture(node):
                for value in _writes_fixture(node, check_deadline):
                    mark(value, "test_fixture")
                    artificial(value)
                if MOCK_NAME.match(node.name):
                    artificial(node)
                    for statement in node.body:
                        if isinstance(statement, ast.Return) and isinstance(statement.value, ast.Dict):
                            for value in statement.value.values:
                                artificial(value, allow_pem_marker=True)
            if is_test and isinstance(node, FUNCTIONS) and node.name.startswith("test_"):
                for value in _mock_paths(node, check_deadline):
                    mark(value, "test_fixture")
                for value in _negative_data(node, check_deadline):
                    mark(value, "test_fixture")
                parameters = {argument.arg for argument in (*node.args.args, *node.args.kwonlyargs)}
                named_sources: set[str] = set()
                for child in _walk(node, check_deadline):
                    if isinstance(child, ast.Assert) and isinstance(child.test, ast.Compare):
                        artificial(child.test)
                    if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id in parameters:
                        for argument in child.args:
                            if isinstance(argument, ast.Name):
                                named_sources.add(argument.id)
                            for value in _fixture_sources(argument, check_deadline):
                                mark(value, "test_fixture")
                                artificial(value)
                for statement in node.body:
                    if isinstance(statement, ast.Assign):
                        targets = statement.targets
                    elif isinstance(statement, ast.AugAssign) and isinstance(statement.op, ast.BitOr):
                        targets = [statement.target]
                    else:
                        continue
                    if any(isinstance(target, ast.Name) and target.id in named_sources for target in targets):
                        for value in _fixture_sources(statement.value, check_deadline):
                            mark(value, "test_fixture")
                            artificial(value)
            for name, value in _values(node):
                if name and CREDENTIAL_NAME.fullmatch(name) and (literal := _literal(value)) is not None:
                    if severity := credential_severity(literal):
                        context.credentials[value.lineno].append((severity, column(value.lineno, value.col_offset), literal))
    except (SyntaxError, tokenize.TokenError, ValueError, RecursionError):
        return None
    return context
