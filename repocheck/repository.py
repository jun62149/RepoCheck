import os
import re
import shutil
import signal
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Iterator

from .config import Limits


URL_PATTERN = re.compile(
    r"https://github\.com/([a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?)/"
    r"([a-z0-9_.-]{1,104})/?",
    re.IGNORECASE | re.ASCII,
)
OID_PATTERN = re.compile(rb"[a-f0-9]{40}")


class RepositoryError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class RepositoryAddress:
    owner: str
    name: str

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


def normalize_url(value: str) -> RepositoryAddress:
    match = URL_PATTERN.fullmatch(value.strip(" \t"))
    if match:
        owner, name = match.groups()
        name = name[:-4] if name.lower().endswith(".git") else name
        if "--" not in owner and name not in {"", ".", ".."} and len(name) <= 100:
            return RepositoryAddress(owner, name)
    raise RepositoryError("invalid_repository_url", "Use a GitHub HTTPS repository root URL.", 422)


def git_environment(home: Path) -> dict[str, str]:
    blocked = {"http_proxy", "https_proxy", "all_proxy", "no_proxy", "netrc", "xdg_config_home"}
    env = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith(("GIT_", "GCM_")) and key.lower() not in blocked
    }
    env.update(
        HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home),
        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="https", GIT_TERMINAL_PROMPT="0",
        GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ATTR_NOSYSTEM="1",
        GCM_INTERACTIVE="Never",
    )
    return env


def _stop_process_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        if process.poll() is None:
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=3, check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=3)


def _disk_usage(path: Path, limit: int) -> int:
    total = 0
    for directory, _, files in os.walk(path):
        for name in files:
            try:
                total += (Path(directory) / name).stat(follow_symlinks=False).st_size
            except FileNotFoundError:
                continue  # Git may rename a temporary pack during sampling.
            if total > limit:
                return total
    return total


@dataclass(frozen=True)
class TreeEntry:
    mode: bytes
    kind: bytes
    oid: bytes
    size: int | None
    path: str


def parse_tree(tree: bytes) -> Iterator[TreeEntry]:
    entries = tree.split(b"\0")
    if entries.pop() != b"":
        raise ValueError("Unterminated Git tree output.")
    for entry in entries:
        header, path = entry.split(b"\t", 1)
        mode, kind, oid, size = header.split()
        if not OID_PATTERN.fullmatch(oid) or not path or (size != b"-" and not size.isdigit()):
            raise ValueError("Invalid Git tree entry.")
        yield TreeEntry(mode, kind, oid, None if size == b"-" else int(size),
                        path.decode("utf-8", errors="replace"))


class GitRepository:
    def __init__(self, executable: str, workspace: Path):
        self.path = workspace / "source.git"
        self.env = git_environment(workspace)
        self.command = [
            executable, "-c", "protocol.https.allow=always",
            "-c", "http.followRedirects=false", "-c", "http.sslVerify=true",
            "-c", "credential.helper=", "-c", "credential.interactive=never",
            "-c", "fetch.fsckObjects=true", "-c", "gc.auto=0",
            "-c", "maintenance.auto=false",
            "-c", f"core.hooksPath={workspace / 'disabled-hooks'}",
        ]
        self.workspace = workspace

    def clone(self, address: RepositoryAddress, limits: Limits) -> None:
        deadline = time.monotonic() + limits.clone_seconds
        args = [
            *self.command, "clone", "--bare", "--depth=1", "--single-branch",
            "--no-tags", "--no-recurse-submodules", "--template=", "--",
            f"{address.url}.git", str(self.path),
        ]
        process = subprocess.Popen(
            args, cwd=self.workspace, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=os.name != "nt",
        )
        try:
            while True:
                if _disk_usage(self.path, limits.clone_bytes) > limits.clone_bytes:
                    raise RepositoryError("clone_size_limit", "Repository exceeded the clone storage budget.", 413)
                if time.monotonic() >= deadline:
                    raise RepositoryError("clone_timeout", "GitHub clone timed out.", 504)
                result = process.poll()
                if result is not None:
                    if _disk_usage(self.path, limits.clone_bytes) > limits.clone_bytes:
                        raise RepositoryError("clone_size_limit", "Repository exceeded the clone storage budget.", 413)
                    if result != 0:
                        raise RepositoryError(
                            "clone_failed",
                            "GitHub clone failed. Check repository visibility, URL and network access.",
                            502,
                        )
                    return
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                _stop_process_tree(process)

    def _git_args(self, *args: str) -> list[str]:
        return [*self.command, f"--git-dir={self.path}", *args]

    def _read(self, *args: str, deadline: float, data: bytes | None = None) -> bytes:
        try:
            return subprocess.run(
                self._git_args(*args), cwd=self.workspace, env=self.env,
                input=data if data is not None else b"", stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=max(0.001, deadline - time.monotonic()),
                check=True,
            ).stdout
        except subprocess.TimeoutExpired:
            raise RepositoryError("scan_timeout", "Repository scan reached its time budget.", 504) from None
        except (OSError, subprocess.CalledProcessError):
            raise RepositoryError("object_read_failed", "Unable to read Git commit or objects.", 502) from None

    def head(self, deadline: float) -> str:
        try:
            oid = self._read("rev-parse", "--verify", "HEAD^{commit}", deadline=deadline).strip()
        except RepositoryError as exc:
            if exc.code == "object_read_failed":
                raise RepositoryError(
                    "commit_unavailable", "Repository has no readable default-branch commit.", 502,
                ) from None
            raise
        if not OID_PATTERN.fullmatch(oid):
            raise RepositoryError("invalid_commit", "Git did not return a supported commit SHA.", 502)
        return oid.decode("ascii")

    def tree(self, sha: str, limit: int, deadline: float) -> bytes:
        with subprocess.Popen(
            self._git_args("ls-tree", "-rlz", "--full-tree", sha),
            cwd=self.workspace, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as process:
            stream = process.stdout
            assert stream is not None
            output: list[bytes] = []

            def read_output() -> None:
                try:
                    output.append(stream.read(limit + 1))
                except OSError:
                    pass  # The main thread turns a missing result into a structured error.

            reader = Thread(target=read_output, daemon=True)
            reader.start()
            try:
                reader.join(max(0, deadline - time.monotonic()))
                if reader.is_alive():
                    raise subprocess.TimeoutExpired("ls-tree", 0)
                if not output:
                    raise RepositoryError("tree_read_failed", "Unable to read the commit tree.", 502)
                if len(output[0]) > limit:
                    raise RepositoryError("tree_size_limit", "Commit tree metadata exceeded the output budget.", 413)
                if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                    raise RepositoryError("tree_read_failed", "Unable to read the commit tree.", 502)
                return output[0]
            except subprocess.TimeoutExpired:
                raise RepositoryError("scan_timeout", "Repository scan reached its time budget.", 504) from None
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()
                reader.join()

    def blobs(self, entries: list[TreeEntry], deadline: float) -> Iterator[bytes]:
        # The same immutable object IDs and sizes were obtained from ls-tree.
        data = self._read("cat-file", "--batch", deadline=deadline,
                          data=b"".join(entry.oid + b"\n" for entry in entries))
        cursor = 0
        for entry in entries:
            assert entry.size is not None
            header = entry.oid + b" blob " + str(entry.size).encode("ascii") + b"\n"
            start = cursor + len(header)
            end = start + entry.size
            if data[cursor:start] != header or data[end:end + 1] != b"\n":
                raise RepositoryError("object_read_failed", "Git returned unexpected blob data.", 502)
            yield data[start:end]
            cursor = end + 1
        if cursor != len(data):
            raise RepositoryError("object_read_failed", "Git returned unexpected blob data.", 502)


@contextmanager
def acquire_repository(address: RepositoryAddress, limits: Limits) -> Iterator[GitRepository]:
    executable = shutil.which("git")
    if not executable:
        raise RepositoryError("git_unavailable", "Git CLI is not available on the server.", 503)
    with TemporaryDirectory(prefix="repocheck-") as directory:
        repository = GitRepository(executable, Path(directory))
        repository.clone(address, limits)
        yield repository
