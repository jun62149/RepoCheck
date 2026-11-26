import re
from bisect import bisect_right
from dataclasses import dataclass
from typing import Literal


WINDOWS_SCRIPTS = {".bat": "batch", ".cmd": "command", ".ps1": "powershell", ".vbs": "vbscript"}
DOTENV_TEMPLATE = re.compile(r"\.env(?:\.[^.]+)*\.(?:example|sample|template|dist)", re.I)

MANIFESTS = {
    "pyproject.toml": "python", "pipfile": "python", "setup.py": "python",
    "setup.cfg": "python", "poetry.lock": "python", "uv.lock": "python",
    "package.json": "node", "package-lock.json": "node", "pnpm-lock.yaml": "node",
    "yarn.lock": "node", "deno.json": "node", "deno.jsonc": "node",
    "pom.xml": "java", "build.gradle": "java", "build.gradle.kts": "java",
    "go.mod": "go", "go.sum": "go", "cargo.toml": "rust", "cargo.lock": "rust",
    "directory.packages.props": "dotnet", "packages.config": "dotnet",
    "packages.lock.json": "dotnet",
    "gemfile": "ruby", "composer.json": "php",
}
MANIFEST_SUFFIXES = {".csproj": "dotnet", ".fsproj": "dotnet", ".vbproj": "dotnet"}
REQUIREMENTS = re.compile(r"requirements(?:[-_.][\w.-]+)?\.(?:txt|in)", re.I)

ENTRY_FILES = {
    "main.py": "python", "app.py": "python", "manage.py": "python",
    "__main__.py": "python", "asgi.py": "python", "wsgi.py": "python",
    "server.js": "node", "server.ts": "node", "index.js": "node",
    "index.ts": "node", "app.js": "node", "main.go": "go", "main.rs": "rust",
    "application.java": "java", "main.java": "java", "program.cs": "dotnet",
    "startup.cs": "dotnet", "launchsettings.json": "dotnet",
    "start.sh": "posix_shell", "run.sh": "posix_shell", "entrypoint.sh": "posix_shell",
    "procfile": "procfile", "dockerfile": "container",
    "compose.yaml": "compose", "compose.yml": "compose",
    "docker-compose.yml": "compose", "docker-compose.yaml": "compose",
}
CROSS_PLATFORM_FILES = {
    name: ENTRY_FILES[name] for name in (
        "dockerfile", "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"
    )
} | {"gradlew": "gradle_wrapper", "mvnw": "maven_wrapper", "makefile": "make"}

README_NAME = re.compile(r"readme(?:[._-].+)?", re.I)
README_TOPICS = {
    "installation": r"(?:install(?:ation|ing)?(?: (?:the project|dependencies))?|dependencies|prerequisites"
                    r"|安装(?:项目|依赖|步骤|说明)?|依赖安装)",
    "configuration": r"(?:config(?:uration|uring)?|settings|environment variables|配置(?:说明|环境)?|环境变量)",
    "startup": r"(?:run(?:ning)?(?: (?:the )?(?:app(?:lication)?|project|service))?|start(?:up|ing)?"
               r"|usage|quick[- ]?start|getting started|启动(?:项目|应用|服务|说明)?|运行(?:项目|应用|服务)?|使用)",
}
README_HEADINGS = re.compile(
    r"^[ \t]{0,3}#{1,6}[ \t]+(.+)$|^([^\r\n]+)\r?\n[ \t]*(?:={2,}|-{2,})[ \t]*$",
    re.M,
)
README_COMMANDS = {
    "installation": re.compile(
        r"^(?:(?:python3?\s+-m\s+)?pip3?\s+install|(?:npm|pnpm|yarn)\s+install|npm\s+ci"
        r"|uv\s+sync|poetry\s+install)(?:\s|$)", re.I,
    ),
    "startup": re.compile(
        r"^(?:docker(?:-|\s+)compose\s+up|(?:npm|pnpm|yarn)\s+(?:run\s+)?(?:start|dev|serve|preview)"
        r"|python3?\s+(?:-m\s+(?!(?:pip|pytest|venv|build)\b)[\w.]+|(?:app|main|server|run)\.py"
        r"|manage\.py\s+runserver)|(?:\./|bash\s+|sh\s+)(?:run|start)\.sh)(?:\s|$)", re.I,
    ),
}


def manifest_kind(name: str, extension: str) -> str | None:
    if REQUIREMENTS.fullmatch(name):
        return "python"
    return MANIFESTS.get(name) or MANIFEST_SUFFIXES.get(extension)


def readme_evidence(text: str) -> dict[str, list[str]]:
    headings = [re.sub(r"[ \t]+#+[ \t]*$", "", title or setext).strip().rstrip(":：")
                for title, setext in README_HEADINGS.findall(text)]
    commands = [line.strip().removeprefix("$ ").strip().strip("`")
                for line in text.split("\n")]
    evidence = {}
    for topic, pattern in README_TOPICS.items():
        sources = []
        if any(re.fullmatch(pattern, heading, re.I) for heading in headings):
            sources.append("heading")
        command = README_COMMANDS.get(topic)
        if command and any(command.match(line) for line in commands):
            sources.append("command")
        if sources:
            evidence[topic] = sources
    return evidence


@dataclass(frozen=True)
class TextRule:
    id: str
    pattern: re.Pattern[str]
    evidence: str


CLOUD_TOKEN = r"(?:AKID[A-Za-z0-9]{12,}|(?:AKIA|ASIA)[A-Z0-9]{12,})"
GITHUB_PAT = r"(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{50,})"
SK_TOKEN = r"sk-[A-Za-z0-9_-]{16,}"
CREDENTIAL_KEY = (
    r"(?:api[_-]?(?:key|token)|access[_-]?(?:key|token)(?:[_-]?id)?|secret[_-]?(?:key|token)|"
    r"client[_-]?secret|auth[_-]?token|token|password|passwd|private[_-]?key)"
)
CREDENTIAL_NAME = re.compile(CREDENTIAL_KEY, re.I)
GENERIC_CREDENTIAL = TextRule(
    "SEC006",
    re.compile(r"\b" + CREDENTIAL_KEY + r"""["']?[ \t]*[:=][ \t]*"""
               r"""(?:"((?:\\.|[^"\\])*)"|'((?:\\.|[^'\\])*)'|((?!#)[^\s"'{}(),;]+))""", re.I),
    "Credential-like assignment: [REDACTED]",
)
CredentialSeverity = Literal["high", "low"]

SECRET_RULES = (
    TextRule("SEC001", re.compile(r"(?<![\w-])" + SK_TOKEN, re.ASCII),
             "Key with sk- prefix: [REDACTED]"),
    TextRule("SEC002", re.compile(r"(?<![\w-])" + CLOUD_TOKEN, re.ASCII),
             "Cloud credential identifier: [REDACTED]"),
    TextRule("SEC003", re.compile(r"\bBearer[ \t]+([A-Za-z0-9._~+/-]{12,}={0,2})", re.I),
             "Bearer token: [REDACTED]"),
    TextRule("SEC004", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
             "Private key marker: [REDACTED]"),
    GENERIC_CREDENTIAL,
    TextRule("SEC007", re.compile(r"(?<![\w-])" + GITHUB_PAT + r"(?![A-Za-z0-9_])", re.ASCII),
             "GitHub personal access token pattern: [REDACTED]"),
)
PLACEHOLDER = re.compile(
    r"(?:your|example|sample|dummy|placeholder|replace[_-]?me)(?:[_-]|$)"
    r"|(?:changeme|password|redacted|null|undefined|x{8,}|0{8,}|\*+)$"
    r"|(?:<[^<>]+>|\$\{[^{}]+\}|\$[A-Z_][A-Z0-9_]*|%[A-Z_][A-Z0-9_]*%|\{\{.*\}\})$",
    re.I,
)
LABEL_KEY_PREFIX = re.compile("|".join((SK_TOKEN, CLOUD_TOKEN, GITHUB_PAT)), re.ASCII)
SYNTHETIC_MARKER = re.compile(
    r"synthetic(?:only|payload|[-_.])|(?:fake(?:password|[-_])|(?:dummy|demo)\d|fixture[-_])"
    r"|simulation[-_]marker|(?:replace[-_](?:with[-_])?your[-_])", re.I,
)
TEMPLATE_INSTRUCTION = re.compile(r"(?:sk-)?replace[-_](?:with[-_])?your[-_][\w-]+$", re.I)
EXAMPLE_MARKER = re.compile(r"\b(?:example|sample|placeholder|synthetic|dummy)\b|示例|占位", re.I)
REGEX_ARGUMENT = re.compile(
    r"\b(?:re\.(?:compile|match|search)|new\s+RegExp)\s*\(\s*"
    r"""(?:[rubf]{1,2})?(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)""",
    re.I,
)
PATH_RULES = (
    TextRule("PATH001", re.compile(
        r"(?<![\w:/\\])(?i:[a-z]):[\\/]+(?:Users|Documents and Settings)[\\/]+[\w.-]", re.I),
             "Windows user-directory absolute path: [REDACTED]"),
    TextRule("PATH002", re.compile(r"(?<![\w:/\\])[A-Za-z]:[\\/]+[\w.$~-]"),
             "Windows drive absolute path: [REDACTED]"),
    TextRule("PATH003", re.compile(r"(?<![\w:/\\])/(?:Users|home)/[\w.-]"),
             "POSIX user-directory absolute path: [REDACTED]"),
    TextRule("PATH004", re.compile(r"(?<![\w:/\\])/(?:opt|srv|var/(?:lib|log)|mnt|root|etc|tmp|Volumes|usr/local)/[\w.-]"),
             "POSIX absolute path in an environment-specific directory: [REDACTED]"),
)


def public_label(value: str) -> str:
    # Check the entire label because credential-like values can span separators.
    if LABEL_KEY_PREFIX.search(value) or any(rule.pattern.search(value) for rule in SECRET_RULES):
        return "[REDACTED]"
    clean = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "\ufffd", value)
    return clean if len(clean) <= 512 else clean[:511] + "…"


def secret_occurrences(line: str, *, include_generic: bool = True):
    for rule in SECRET_RULES:
        if rule is GENERIC_CREDENTIAL and not include_generic:
            continue
        for match in rule.pattern.finditer(line):
            if not match.lastindex:
                yield rule, match
                continue
            value = next(group for group in match.groups() if group is not None).strip()
            if len(value) >= 8 and not PLACEHOLDER.match(value):
                yield rule, match


def secret_matches(line: str, *, include_generic: bool = True):
    for rule, _ in secret_occurrences(line, include_generic=include_generic):
        yield rule


def credential_severity(value: str, *, uncertain: bool = False) -> CredentialSeverity | None:
    value = value.strip()
    if len(value) < 8 or PLACEHOLDER.match(value) or any(mark in value for mark in ("$" + "{", "{{")):
        return None
    # A name and a long word alone are weak evidence. Keep the signal without a security deduction.
    if (not uncertain and re.search(r"[a-z]", value, re.I) and re.search(r"\d|[^\w\s-]", value)
            and not any(char.isspace() for char in value)):
        return "high"
    return "low"


def text_credentials(line: str, *, data_file: bool, uncertain: bool = False):
    """Conservative literal fallback for configuration and non-Python text."""
    for match in GENERIC_CREDENTIAL.pattern.finditer(line):
        quoted = match[3] is None
        if not quoted and (not data_file or line[:match.start()].strip() not in {"", "export", "-"}):
            continue
        remainder = line[match.end():].lstrip()
        if remainder and not remainder.startswith((",", ";", "}", "]", ")", "#", "//")):
            continue
        group = next(index for index in (1, 2, 3) if match[index] is not None)
        value = match[group]
        if severity := credential_severity(value, uncertain=uncertain):
            yield severity, match.start(group), value


def path_occurrences(line: str):
    # Exclude the first quoted argument only, leaving paths elsewhere on the line visible.
    regex_arguments = [match.span() for match in REGEX_ARGUMENT.finditer(line)]
    starts = [start for start, _ in regex_arguments]
    for rule in PATH_RULES:
        for match in rule.pattern.finditer(line):
            position = match.start()
            argument = bisect_right(starts, position) - 1
            if argument >= 0 and position < regex_arguments[argument][1]:
                continue
            if rule.id != "PATH002" or not PATH_RULES[0].pattern.match(line, position):
                yield rule, position
