"""Local QA-only ASGI entry point using a synthetic, versioned Git tree."""

import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from repocheck import api, scanner
from repocheck.config import DEFAULT_LIMITS
from repocheck.repository import GitRepository


COMPLETE = "https://github.com/example/local-fixture"
PARTIAL = "https://github.com/example/local-fixture-partial"
WORKSPACE = TemporaryDirectory(prefix="repocheck-browser-fixture-")
root = Path(WORKSPACE.name)
checkout = root / "fixture"
checkout.mkdir()
git = shutil.which("git")
if not git:
    raise RuntimeError("Git CLI is required for the browser fixture.")
repository = GitRepository(git, root)
repository.path = checkout / ".git"

files = {
    "README.md": "# Local QA fixture\n\n## Installation\n\npip install -r requirements.txt\n\n"
                 "## Configuration\n\nUse the environment template.\n\n"
                 "## Quick start\n\npython app.py\n\nExample directory: /home/example/project\n",
    "app.py": "# Synthetic sample for browser checks\n"
              "archive = '/home/example/archive'\n"
              r"report = r'D:\exports\report'" "\n",
    "src/worker.py": "token = 'sk-StageThreeSyntheticPayload1234'\n"
                     "password = 'StageThreeFakePassword987!'\n",
    "requirements.txt": "fastapi\n",
    "docker-compose.yml": "services: {}\n",
    "start.sh": "#!/bin/sh\npython app.py\n",
    "tools/start.ps1": "Write-Host 'Local fixture'\n",
    ".env.production": "API_KEY=sk-StageThreeSyntheticPayload1234\n",
    ".env.example": "API_KEY=your_api_key\n",
    "build/archive.txt": ("fixture payload\n" * 60),
}
for relative, content in files.items():
    path = checkout / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode())


def git_run(*args):
    subprocess.run([*repository.command, "-C", str(checkout), *args], env=repository.env,
                   check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


git_run("init", "-q", "-b", "main", "--template=")
git_run("add", "-f", ".")
git_run("-c", "user.name=RepoCheck QA", "-c", "user.email=qa@example.invalid",
        "commit", "-qm", "Create synthetic browser fixture")
original_acquire = scanner.acquire_repository


@contextmanager
def fixture_acquire(address, limits):
    if address.url in (COMPLETE, PARTIAL):
        yield repository
    else:
        with original_acquire(address, limits) as acquired:
            yield acquired


def fixture_scan(url):
    limits = replace(DEFAULT_LIMITS, file_bytes=512) if url == PARTIAL else DEFAULT_LIMITS
    return scanner.scan_repository(url, limits)


scanner.acquire_repository = fixture_acquire
api.scan_repository = fixture_scan
app = api.app
