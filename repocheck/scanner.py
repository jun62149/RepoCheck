import json
import re
import time
from datetime import UTC, datetime
from pathlib import PurePosixPath

from . import rules
from .config import DEFAULT_LIMITS, Limits
from .container_context import ContainerPaths
from .models import Finding, FindingContext, Notice, ProjectFile, Readme, Repository, ScanResult
from .python_context import PythonContext, inspect_python
from .repository import GitRepository, RepositoryError, TreeEntry, acquire_repository, normalize_url, parse_tree


SCAN_RULE_VERSION = "2.2"
NOTICES = {
    "tree_entry_limit": "Tree enumeration stopped at the entry limit.",
    "symlink": "Git symbolic links were skipped without dereferencing targets.",
    "submodule": "Git submodules were skipped.",
    "unsupported_entry": "Unsupported Git tree entries were skipped.",
    "file_size_limit": "Files above the individual text size limit were skipped.",
    "text_candidate_limit": "The number of candidate files reached the read limit.",
    "total_bytes_limit": "Files exceeding the remaining text byte budget were skipped.",
    "binary": "Binary-looking files were skipped.",
    "unsupported_encoding": "Files with unsupported text encodings were skipped.",
    "line_limit": "Lines exceeding the length limit were skipped.",
    "finding_limit": "Additional findings were omitted after reaching a category limit.",
    "inventory_limit": "Additional inventory items were omitted after reaching a list limit.",
}
EXPECTED_EXCLUSIONS = {"binary", "symlink", "submodule"}
DOC_EXTENSIONS = {".md", ".rst", ".adoc", ".org"}
EXAMPLE_DIRS = {"example", "examples", "sample", "samples", "fixture", "fixtures"}
CONFIG_NAMES = {"config", "settings", "application", "appsettings", "launchsettings"}
CONFIG_SUFFIXES = {".cfg", ".conf", ".ini", ".json", ".properties", ".toml", ".xml", ".yaml", ".yml"}
CONFIG_SCALARS = {".cfg", ".conf", ".ini", ".properties", ".yaml", ".yml"}
SOURCE_SUFFIXES = {
    ".bat", ".c", ".cmd", ".cpp", ".cs", ".fs", ".go", ".h", ".java", ".js",
    ".jsx", ".kt", ".php", ".ps1", ".py", ".rb", ".rs", ".sh", ".ts", ".tsx", ".vb", ".vbs",
}
LOW_PRIORITY_DIRS = EXAMPLE_DIRS | {"build", "dist", "node_modules", "vendor"}
NODE_START_SCRIPTS = {"start", "dev", "serve", "preview"}
BINARY_PREFIXES = (b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")
TEST_FAILURE_LOG = re.compile(r"^={5,}\s+FAILURES\s+={5,}\s*$", re.M)
TEST_FAILURE_DETAIL = re.compile(r"""^\s*E\s+|^\s+['"].+['"] is contained here:\s*$""")
NON_RUNTIME_PATHS = {"documentation", "usage", "test_fixture", "container"}
PATH_CONTEXT_MESSAGES = {
    "documentation": "Path literal in documentation or a source comment.",
    "usage": "Path literal in CLI usage text.",
    "test_fixture": "Path literal used as test data, a rejection case or a mocked replacement.",
    "container": "Path in an explicitly recognized container filesystem operation or mount.",
    "platform_fallback": "Standard Windows fallback used only in the Windows branch. Check unusual installations.",
    "runtime": "An absolute path is passed directly to a file-opening call.",
    None: "Check whether this absolute path is required at runtime.",
}


class Scanner:
    def __init__(self, result: ScanResult, limits: Limits, deadline: float):
        self.result = result
        self.coverage = result.coverage
        self.limits = limits
        self.deadline = deadline
        self.readmes: dict[str, Readme] = {}
        self.finding_counts: dict[str, int] = {}
        self.python_fallbacks = 0

    def skip(self, code: str) -> None:
        self.coverage.skipped[code] = self.coverage.skipped.get(code, 0) + 1

    def check_deadline(self) -> None:
        if time.monotonic() >= self.deadline:
            raise RepositoryError("scan_timeout", "Repository scan reached its time budget.", 504)

    def add_finding(self, finding: Finding) -> None:
        count = self.finding_counts.get(finding.category, 0)
        if count >= self.limits.findings:
            self.skip("finding_limit")
            return
        self.finding_counts[finding.category] = count + 1
        self.result.findings.append(finding)

    def add_inventory(self, items: list, item: ProjectFile | Readme) -> None:
        if len(items) >= self.limits.inventory_items:
            self.skip("inventory_limit")
        else:
            items.append(item)

    def credential_finding(self, rule: rules.TextRule, path: str, number: int, position: int, value: str,
                           line: str, python: PythonContext | None, *, strong: bool,
                           example: bool, test_log: bool) -> None:
        context = None
        if python is not None and (rule.id == "SEC004" or rules.SYNTHETIC_MARKER.search(value)):
            context = python.credential_context(number, position, pem=rule.id == "SEC004")
        if context is None and (
            (example and rules.TEMPLATE_INSTRUCTION.fullmatch(value))
            or ((example or (python is not None and python.path_context(number, position) == "documentation"))
                and rules.EXAMPLE_MARKER.search(line[:position]) and rules.SYNTHETIC_MARKER.search(value))
        ):
            context = "documentation"
        if context is None and test_log and TEST_FAILURE_DETAIL.search(line) and rules.SYNTHETIC_MARKER.search(value):
            context = "synthetic_test"
        severity = "info" if context else "high" if strong else "low"
        self.add_finding(Finding(
            category="sensitive_information", severity=severity, certainty="suspected",
            confidence="high" if rule.id != "SEC006" else "medium" if strong else "low",
            disposition="context_only" if context else "review", context=context,
            path=path, line=number, rule_id=rule.id, evidence=rule.evidence,
            message=("Credential-like pattern retained with explicit synthetic, template or rule context."
                     if context else "Credential-like pattern detected. Validity was not verified."
                     if strong else "Weak credential signal from a literal value."),
        ))

    def inventory(self, entry: TreeEntry) -> None:
        path = rules.public_label(entry.path)
        name = PurePosixPath(entry.path).name.lower()
        extension = PurePosixPath(name).suffix
        outcome = self.result.completeness
        if rules.README_NAME.fullmatch(name):
            readme = Readme(path=path)
            self.add_inventory(outcome.readmes, readme)
            if outcome.readmes and outcome.readmes[-1] is readme:
                self.readmes[entry.path] = readme
        ecosystem = rules.manifest_kind(name, extension)
        if ecosystem:
            self.add_inventory(outcome.dependency_manifests, ProjectFile(path=path, kind=ecosystem, rule_id="INV003"))
        if name in rules.ENTRY_FILES:
            self.add_inventory(outcome.startup_entries,
                               ProjectFile(path=path, kind=rules.ENTRY_FILES[name], rule_id="INV004"))
        if name in rules.CROSS_PLATFORM_FILES:
            self.add_inventory(outcome.cross_platform_files,
                               ProjectFile(path=path, kind=rules.CROSS_PLATFORM_FILES[name], rule_id="INV005"))
        if extension in rules.WINDOWS_SCRIPTS:
            self.add_finding(Finding(
                category="windows_script", severity="low", certainty="observed", rule_id="WIN001",
                confidence="high",
                path=path, file_type=rules.WINDOWS_SCRIPTS[extension], evidence=extension,
                message="Script presence is verified. Check whether startup depends on a Windows-specific runtime.",
            ))
        if (name == ".env" or name.startswith(".env.")) and not rules.DOTENV_TEMPLATE.fullmatch(name):
            self.add_finding(Finding(
                category="sensitive_information", severity="medium", certainty="observed", rule_id="SEC005",
                confidence="high",
                path=path, evidence="Tracked dotenv file",
                message="A dotenv file is tracked at the scanned commit. Its presence alone does not establish a leak.",
            ))

    def candidates(self, tree: bytes) -> list[TreeEntry]:
        files = []
        for entry in parse_tree(tree):
            self.check_deadline()
            if self.coverage.entries_seen >= self.limits.tree_entries:
                self.skip("tree_entry_limit")
                break
            self.coverage.entries_seen += 1
            if entry.mode == b"120000":
                self.skip("symlink")
            elif entry.mode == b"160000":
                self.skip("submodule")
            elif entry.kind == b"blob" and entry.mode in {b"100644", b"100755"} and entry.size is not None:
                self.coverage.regular_files_seen += 1
                self.inventory(entry)
                files.append(entry)
            else:
                self.skip("unsupported_entry")
        else:
            self.coverage.tree_complete = True

        def priority(entry: TreeEntry) -> int:
            path = PurePosixPath(entry.path.lower())
            if path.name == ".env" or path.name.startswith(".env."):
                return 0
            if entry.path in self.readmes or path.name in rules.ENTRY_FILES or path.name in rules.CROSS_PLATFORM_FILES:
                return 1
            if any(part in LOW_PRIORITY_DIRS for part in path.parts[:-1]):
                return 4
            if rules.manifest_kind(path.name, path.suffix) or (
                path.suffix in CONFIG_SUFFIXES
                and (path.stem.split(".")[0] in CONFIG_NAMES or "config" in path.parts[:-1])
            ):
                return 2
            return 3 if path.suffix in SOURCE_SUFFIXES else 4

        candidates = []
        planned_bytes = 0
        for entry in sorted(files, key=priority):
            self.check_deadline()
            assert entry.size is not None
            if entry.size > self.limits.file_bytes:
                self.skip("file_size_limit")
            elif len(candidates) >= self.limits.text_candidates:
                self.skip("text_candidate_limit")
            elif planned_bytes + entry.size > self.limits.total_bytes:
                self.skip("total_bytes_limit")
            else:
                candidates.append(entry)
                planned_bytes += entry.size
        return candidates

    def read_files(self, repository: GitRepository, candidates: list[TreeEntry]) -> None:
        # Keep each Git pipe reply small while avoiding a process per file.
        for offset in range(0, len(candidates), 16):
            self.check_deadline()
            batch = candidates[offset:offset + 16]
            for entry, raw in zip(batch, repository.blobs(batch, self.deadline), strict=True):
                self.check_deadline()
                self.coverage.files_read += 1
                self.coverage.bytes_read += len(raw)
                if raw.startswith(BINARY_PREFIXES):
                    self.skip("binary")
                    continue
                try:
                    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                        text = raw.decode("utf-16")
                    elif b"\0" in raw:
                        self.skip("binary")
                        continue
                    else:
                        text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    self.skip("unsupported_encoding")
                    continue
                if any(ord(char) < 32 and char not in "\t\r\n\f" for char in text):
                    self.skip("binary")
                    continue
                self.inspect_text(entry.path, text)
                self.coverage.text_files_scanned += 1

    def inspect_text(self, raw_path: str, text: str) -> None:
        path = rules.public_label(raw_path)
        relative = PurePosixPath(raw_path.lower())
        text = text.replace("\r\n", "\n")
        lines = text.split("\n")
        if raw_path in self.readmes:
            short_lines = [line if len(line) <= self.limits.line_chars else "" for line in lines]
            readme = self.readmes[raw_path]
            evidence = rules.readme_evidence("\n".join(short_lines))
            readme.sections = list(evidence)
            readme.section_evidence = evidence
        if relative.name == "package.json":
            try:
                manifest = json.loads(text)
                scripts = manifest.get("scripts") if isinstance(manifest, dict) else None
            except (ValueError, RecursionError):
                scripts = None
            if isinstance(scripts, dict) and any(
                isinstance(scripts.get(name), str) and scripts[name].strip() for name in NODE_START_SCRIPTS
            ):
                self.add_inventory(self.result.completeness.startup_entries,
                                   ProjectFile(path=path, kind="node_package_script", rule_id="INV006"))
        documentation = (
            relative.suffix in DOC_EXTENSIONS or raw_path in self.readmes
            or (relative.suffix == ".txt" and relative.parts[0] == "docs")
            or bool(rules.DOTENV_TEMPLATE.fullmatch(relative.name))
        )
        python_file = relative.suffix in {".py", ".pyi"}
        python_context = None
        if python_file:
            is_test = (relative.name.startswith("test_") or relative.stem.endswith("_test")
                       or any(part in {"test", "tests"} for part in relative.parts[:-1]))
            python_context = inspect_python(text, lines, is_test, self.check_deadline)
            if python_context is None:
                self.python_fallbacks += 1
        data_file = (relative.suffix in CONFIG_SCALARS or relative.name == ".env"
                     or relative.name.startswith(".env."))
        container = ContainerPaths(relative)
        example = documentation or PurePosixPath(relative.stem).suffix in {".sample", ".example", ".template"}
        test_log = bool(relative.suffix in {".txt", ".log"} and TEST_FAILURE_LOG.search(text))
        for number, line in enumerate(lines, 1):
            if number % 64 == 1:
                self.check_deadline()
            container.inspect(line)
            if len(line) > self.limits.line_chars:
                self.skip("line_limit")
                continue
            for rule, match in rules.secret_occurrences(line, include_generic=False):
                self.credential_finding(rule, path, number, match.start(), match[0], line, python_context,
                                        strong=True, example=example, test_log=test_log)
            literal_severities = (python_context.credentials.get(number, ()) if python_context is not None
                                  else rules.text_credentials(line, data_file=data_file,
                                                              uncertain=python_file or documentation))
            for severity, position, value in literal_severities:
                self.credential_finding(rules.GENERIC_CREDENTIAL, path, number, position, value, line, python_context,
                                        strong=severity == "high", example=example, test_log=test_log)
            occurrences: dict[rules.TextRule, FindingContext | None] = {}
            for rule, position in rules.path_occurrences(line):
                context = "documentation" if documentation else (
                    python_context.path_context(number, position) if python_context is not None else None
                )
                if context is None and container.contains(line, position):
                    context = "container"
                if (rule not in occurrences or context == "runtime"
                        or (occurrences[rule] in NON_RUNTIME_PATHS and context not in NON_RUNTIME_PATHS)):
                    occurrences[rule] = context
            for rule, context in occurrences.items():
                informational = context in NON_RUNTIME_PATHS
                self.add_finding(Finding(
                    category="hardcoded_path", severity="info" if informational else "medium", certainty="suspected",
                    disposition="context_only" if informational else "actionable" if context == "runtime" else "review",
                    context=context,
                    confidence="high" if context else "low" if python_file and python_context is None else "medium",
                    path=path, line=number, rule_id=rule.id, evidence=rule.evidence,
                    message=PATH_CONTEXT_MESSAGES[context],
                ))


def scan_repository(url: str, limits: Limits = DEFAULT_LIMITS) -> tuple[ScanResult, int]:
    started = datetime.now(UTC)
    result = ScanResult(status="failed", started_at=started, finished_at=started)
    status = 200
    scanner = None
    try:
        address = normalize_url(url)
        owner, name = rules.public_label(address.owner), rules.public_label(address.name)
        result.repository = Repository(url=f"https://github.com/{owner}/{name}", owner=owner, name=name)
        with acquire_repository(address, limits) as repository:
            deadline = time.monotonic() + limits.scan_seconds
            result.commit_sha = repository.head(deadline)
            scanner = Scanner(result, limits, deadline)
            tree = repository.tree(result.commit_sha, limits.tree_output_bytes, deadline)
            candidates = scanner.candidates(tree)
            scanner.read_files(repository, candidates)
    except RepositoryError as exc:
        result.error = Notice(code=exc.code, message=str(exc))
        status = exc.status
    except (OSError, ValueError):
        result.error = Notice(code="repository_read_failed", message="Unable to process the temporary Git repository.")
        status = 502

    for code in result.coverage.skipped:
        result.warnings.append(Notice(code=code, message=NOTICES[code]))
    if scanner is not None and scanner.python_fallbacks:
        result.warnings.append(Notice(
            code="python_context_unavailable",
            message=f"{scanner.python_fallbacks} Python file(s) used text rules because syntax context was unavailable.",
        ))
    if result.error is None:
        result.status = "partial" if result.coverage.skipped.keys() - EXPECTED_EXCLUSIONS else "completed"
    elif result.coverage.entries_seen or result.coverage.tree_complete:
        result.status = "partial"
        result.warnings.append(result.error)
        result.error = None
        status = 200
    result.finished_at = datetime.now(UTC)
    return result, status
