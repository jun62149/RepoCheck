import re
from dataclasses import dataclass


WINDOWS_SCRIPTS = {".bat": "batch", ".cmd": "command", ".ps1": "powershell", ".vbs": "vbscript"}
DOTENV_TEMPLATE = re.compile(r"(?:^|[._-])(?:example|sample|template|dist)(?:[._-]|$)", re.I)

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
    "installation": r"\b(?:install(?:ation|ing)?|dependencies|prerequisites)\b|安装|依赖",
    "configuration": r"\b(?:config(?:uration|uring)?|settings|environment variables)\b|配置|环境变量",
    "startup": r"\b(?:run(?:ning)?|start(?:up|ing)?|usage|quick[- ]?start|getting started)\b|启动|运行|使用",
}
README_HEADINGS = re.compile(
    r"^\s{0,3}#{1,6}\s+(.+)$|^([^\r\n]+)\r?\n[ \t]*(?:={2,}|-{2,})[ \t]*$",
    re.M,
)


@dataclass(frozen=True)
class TextRule:
    id: str
    pattern: re.Pattern[str]
    evidence: str


SECRET_RULES = (
    TextRule("SEC001", re.compile(r"(?<![\w-])sk-[A-Za-z0-9_-]{16,}", re.ASCII),
             "Key with sk- prefix: [REDACTED]"),
    TextRule("SEC002", re.compile(r"(?<![\w-])(?:AKID|AKIA|ASIA)[A-Z0-9]{12,}", re.ASCII),
             "Cloud credential identifier: [REDACTED]"),
    TextRule("SEC003", re.compile(r"\bBearer[ \t]+([A-Za-z0-9._~+/-]{12,}={0,2})", re.I),
             "Bearer token: [REDACTED]"),
    TextRule("SEC004", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
             "Private key marker: [REDACTED]"),
    TextRule("SEC006", re.compile(
        r"""\b(?:api[_-]?key|access[_-]?(?:key|token)(?:[_-]?id)?|secret[_-]?(?:key|token)|"""
        r"""client[_-]?secret|auth[_-]?token|token|password|passwd|private[_-]?key)"""
        r"""["']?[ \t]*[:=][ \t]*["']?([A-Za-z0-9._~+/@%!-]{8,}={0,2})""", re.I),
             "Credential-like assignment: [REDACTED]"),
)
PLACEHOLDER = re.compile(
    r"(?:your|example|sample|dummy|placeholder|replace[_-]?me)(?:[_-]|$)"
    r"|(?:changeme|password|redacted|null|undefined|x{8,}|0{8,})$",
    re.I,
)
LABEL_KEY_PREFIX = re.compile(r"sk-[A-Za-z0-9_-]{16,}|(?:AKID|AKIA|ASIA)[A-Z0-9]{12,}", re.ASCII)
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


def secret_matches(line: str):
    for rule in SECRET_RULES:
        for match in rule.pattern.finditer(line):
            if not match.lastindex or not PLACEHOLDER.match(match[1]):
                yield rule
                break


def path_matches(line: str):
    for rule in PATH_RULES:
        for match in rule.pattern.finditer(line):
            if rule.id != "PATH002" or not PATH_RULES[0].pattern.match(line, match.start()):
                yield rule
                break
