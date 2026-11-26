import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from repocheck.repository import GitRepository


@pytest.fixture
def fake_values():
    return {
        "sk": "sk-RepoCheckSyntheticOnly123456",
        "cloud": "AKIDREPOCHECKDUMMY123456",
        "bearer": "repocheck.synthetic-token.not-valid",
        "password": "RepoCheck_FakePassword987",
        "private": "-----BEGIN PRIVATE KEY-----",
    }


@pytest.fixture
def repository_workspace():
    with TemporaryDirectory(prefix="repocheck-fixture-") as path:
        yield Path(path)


@pytest.fixture
def local_repository(repository_workspace, monkeypatch, fake_values):
    git = shutil.which("git")
    assert git, "Git CLI is required for the local repository fixture"
    checkout = repository_workspace / "target"
    checkout.mkdir()
    repository = GitRepository(git, repository_workspace)
    repository.path = checkout / ".git"

    def run(*args, data=None):
        return subprocess.run(
            [*repository.command, "-C", str(checkout), *args],
            env=repository.env, input=data or b"", capture_output=True, check=True,
        ).stdout.strip().decode("ascii")

    run("init", "-q", "-b", "main", "--template=")
    files = {
        "README.md": "# Example\n## Installation\n## 配置\nQuick start\n-----------\nSee /Users/demo/project.\n",
        "requirements-dev.txt": "",
        "web/package.json": '{"scripts":{"dev":"node server.js","nonstart":"echo test"}}',
        "jvm/pom.xml": "",
        "svc/go.mod": "",
        "native/Cargo.toml": "",
        "client/example.csproj": "",
        "cmd/main.go": "",
        "Dockerfile": "FROM scratch\n",
        "gradlew": "",
        ".env.production": f"PASSWORD={fake_values['password']}",
        ".env.example": "PASSWORD=your_password",
        "data.bin": b"\x00\x01" + fake_values["sk"].encode(),
        "legacy.txt": b"\xffinvalid utf8 text",
        "scripts/install.BAT": "@echo off\n",
        "scripts/run.cmd": "@echo off\n",
        "scripts/run.ps1": "Write-Host demo\n".encode("utf-16"),
        "scripts/tool.vbs": "WScript.Echo 1\n",
        "test/example.py": "x = 'https://example.test/home/alice'\nregex = re.compile(r'/home/alice')\n",
        f"assets/archive-{fake_values['sk']}.txt": "",
        "app.py": "\n".join((
            r"user = 'C:\\Users\\developer\\proj'",
            r"drive = 'D:\deploy\files'",
            "home = '/home/demo/project'",
            "volume = '/opt/myapp/settings'",
            f"api_key = '{fake_values['sk']}'",
            fake_values["cloud"],
            f"Authorization: Bearer {fake_values['bearer']}",
            fake_values["private"],
        )),
    }
    for name, content in files.items():
        path = checkout / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    run("add", "-f", ".")
    run("-c", "user.name=Test Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Initial tree")
    initial = run("rev-parse", "HEAD")
    target = repository_workspace / "outside.txt"
    target.write_text(fake_values["bearer"], encoding="utf-8")
    link_blob = run("hash-object", "-w", "--stdin", data=str(target).encode("utf-8"))
    run("update-index", "--add", "--cacheinfo", f"120000,{link_blob},outside-link")
    run("update-index", "--add", "--cacheinfo", f"160000,{initial},external-module")
    run("-c", "user.name=Test Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Add non-regular entries")
    commit = run("rev-parse", "HEAD")
    (checkout / "untracked.py").write_text(fake_values["sk"], encoding="utf-8")
    (checkout / "README.md").unlink()

    @contextmanager
    def acquire(_address, _limits):
        yield repository

    monkeypatch.setattr("repocheck.scanner.acquire_repository", acquire)
    return repository, commit
