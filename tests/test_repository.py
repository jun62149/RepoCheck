from pathlib import Path
from unittest.mock import Mock

import pytest

from repocheck.config import Limits
from repocheck.repository import RepositoryError, acquire_repository, normalize_url
from repocheck.scanner import scan_repository


@pytest.mark.parametrize("value, normalized", [
    ("HTTPS://GITHUB.COM/Owner/Name.GIT/", "https://github.com/Owner/Name"),
    (" https://github.com/example-org/project_name.v2 ", "https://github.com/example-org/project_name.v2"),
    ("https://github.com/octocat/.github", "https://github.com/octocat/.github"),
])
def test_normalize_url(value, normalized):
    assert normalize_url(value).url == normalized


@pytest.mark.parametrize("value", [
    "http://github.com/a/b", "https://github.com.example.org/a/b",
    "https://github.com@127.0.0.1/a/b", "https://token@github.com/a/b",
    "https://github.com:443/a/b", "https://github.com/a/b?x=1",
    "https://github.com/a/b#frag", "https://github.com/a/b/tree/main",
    "https://github.com/a/%2e%2e", "https://github.com/a/..",
    "file:///tmp/repo", "git@github.com:a/b.git", "https://github.com/a\\b",
    "https://github.com/a/b\n", "https://github.com/a/.git",
])
def test_reject_unsupported_urls(value):
    with pytest.raises(RepositoryError, match="GitHub HTTPS"):
        normalize_url(value)


def test_clone_failure_uses_restricted_options_and_cleans_workspace(monkeypatch):
    launched = {}

    def fail(args, **kwargs):
        launched.update(args=args, **kwargs)
        (kwargs["cwd"] / "source.git").mkdir()
        return Mock(poll=Mock(return_value=128))

    monkeypatch.setenv("GIT_CONFIG_COUNT", "99")
    monkeypatch.setenv("GIT_TRACE", "1")
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.example.invalid")
    monkeypatch.setattr("repocheck.repository.subprocess.Popen", fail)
    result, status = scan_repository("https://github.com/example/absent")
    assert status == 502 and result.status == "failed" and result.error.code == "clone_failed"
    assert not launched["cwd"].exists()
    assert set(launched["args"]) >= {
        "--bare", "--depth=1", "--single-branch", "--no-tags", "--no-recurse-submodules",
        "--template=", "http.followRedirects=false", "https://github.com/example/absent.git",
    }
    assert "shell" not in launched
    assert launched["env"]["GIT_ALLOW_PROTOCOL"] == "https"
    assert set(launched["env"]).isdisjoint({"GIT_TRACE", "GIT_CONFIG_COUNT", "HTTPS_PROXY"})


@pytest.mark.parametrize("limits, expected", [
    (Limits(clone_seconds=0), "clone_timeout"),
    (Limits(clone_bytes=3), "clone_size_limit"),
])
def test_clone_resource_abort(monkeypatch, limits, expected):
    process = Mock(poll=Mock(return_value=None))
    stopped = Mock()
    workspace: Path | None = None

    def start(args, **kwargs):
        nonlocal workspace
        workspace = kwargs["cwd"]
        target = Path(args[-1])
        target.mkdir()
        (target / "pack").write_bytes(b"1234")
        return process

    monkeypatch.setattr("repocheck.repository.subprocess.Popen", start)
    monkeypatch.setattr("repocheck.repository._stop_process_tree", stopped)
    with pytest.raises(RepositoryError) as exc, acquire_repository(normalize_url("https://github.com/a/b"), limits):
        pytest.fail("clone should fail")
    assert exc.value.code == expected
    stopped.assert_called_once_with(process)
    assert workspace is not None and not workspace.exists()


def test_missing_git(monkeypatch):
    monkeypatch.setattr("repocheck.repository.shutil.which", lambda _: None)
    result, status = scan_repository("https://github.com/example/project")
    assert status == 503
    assert result.error.code == "git_unavailable"
