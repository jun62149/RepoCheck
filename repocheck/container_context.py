import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .rules import CROSS_PLATFORM_FILES


DOCKER_RUN = re.compile(r"^\s*RUN\s", re.I)
APT_PATH = re.compile(r"""(?:/etc/apt/sources\.list(?:\.d)?|/var/lib/apt/lists)(?=/|[\s"';|&<>]|$)""")
TMPDIR = re.compile(r"(?:^|\s)TMPDIR=(/tmp/[\w./-]+)(?=\s|$)")
MKDIR = re.compile(r"(?:^|&&|;)\s*(?:mkdir|install\s+-d)\s")
TMPFS_KEY = re.compile(r"^([ ]*)tmpfs:\s*(?:#.*)?$")
TMPFS_ITEM = re.compile(r"^([ ]*)-\s+['\"]?(/[\w./-]+)(?=[:'\"\s]|$)")
PATH_SUFFIX = re.compile(r"""[\s"';|&<>]|$""")


@dataclass
class ContainerPaths:
    file: PurePosixPath
    dockerfile: bool = field(init=False)
    compose: bool = field(init=False)
    continued_run: bool = False
    tmpdir: str | None = None
    tmpfs_indent: int | None = None
    run: bool = False
    declaration: int | None = None
    directory_command: bool = False
    mount: int | None = None

    def __post_init__(self) -> None:
        self.dockerfile = (self.file.name == "dockerfile" or self.file.name.startswith("dockerfile.")
                           or self.file.suffix == ".dockerfile")
        self.compose = CROSS_PLATFORM_FILES.get(self.file.name) == "compose"

    def inspect(self, line: str) -> None:
        if self.dockerfile:
            if re.match(r"^\s*FROM\s", line, re.I):
                self.tmpdir = None
            env = TMPDIR.search(line) if re.match(r"^\s*ENV\s", line, re.I) else None
            self.declaration = None
            if env:
                self.tmpdir = env[1]
                self.declaration = env.start(1)
            self.run = self.continued_run or DOCKER_RUN.match(line) is not None
            self.continued_run = self.run and line.rstrip().endswith("\\")
            command = DOCKER_RUN.sub("", line, count=1)
            self.directory_command = self.run and MKDIR.search(command) is not None
        if self.compose:
            self.mount = None
            if key := TMPFS_KEY.fullmatch(line):
                self.tmpfs_indent = len(key[1])
            elif self.tmpfs_indent is not None and line.strip() and not line.lstrip().startswith("#"):
                indent = len(line) - len(line.lstrip(" "))
                if (item := TMPFS_ITEM.match(line)) and indent >= self.tmpfs_indent:
                    self.mount = item.start(2)
                elif indent <= self.tmpfs_indent:
                    self.tmpfs_indent = None

    def contains(self, line: str, position: int) -> bool:
        if position in (self.declaration, self.mount) or (self.run and APT_PATH.match(line, position)):
            return True
        return bool(self.directory_command and self.tmpdir and line.startswith(self.tmpdir, position)
                    and PATH_SUFFIX.match(line, position + len(self.tmpdir)))
