"""Fixture repositories and isolated CLI analysis runs."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from git_changes import CHANGED_SINCE_ENV
from rules.base import BaseRule
from settings import Settings
from tests.flutter_sdk_fixtures import (
    FLUTTER_VERSION,
    FVM_BINARY,
    NATIVE_STUB,
    make_flutter_sdk,
    pin_flutter,
    write_fixture,
)

CACHE_NAME = "_violations_cache.db"
HIT_MARKER = "Using cached results (no fresh analysis)"
MANIFEST = "name: example\ndependencies:\n  flutter:\n    sdk: flutter\n"
CHANGED_DART = "lib/changed file.dart"
CHANGED_PYTHON = "changed.py"
CLEAN_DART = "lib/nested/clean.dart"
CHANGED = ("--only-changed",)
LONG_AGE = ("--cache-max-age", "720")
PACKAGE_MAP = ".dart_tool/package_config.json"


@dataclass(frozen=True)
class GitCheckout:
    """Run Git commands in a repository owned by one test."""

    root: Path
    git: Path

    def run(self, *args: str) -> str:
        return subprocess.run(
            [str(self.git), "-C", str(self.root), *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()


@pytest.fixture
def git_checkout(tmp_path: Path) -> GitCheckout:
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git is required")
    checkout = GitCheckout(tmp_path / "repo", Path(git))
    checkout.root.mkdir()
    checkout.run("init", "-q")
    checkout.run("config", "user.email", "analyzer-test@example.com")
    checkout.run("config", "user.name", "Analyzer Test")
    return checkout


@dataclass(frozen=True)
class PythonCacheProject:
    """Source and output paths for Python CLI cache trials."""

    root: Path
    rules: Path
    output: Path

    @property
    def args(self) -> list[str]:
        return [
            "--language", "python", "--path", str(self.root), "--verbosity", "minimal",
            "--output", str(self.output), "--rules", str(self.rules),
        ]

    def thresholds(self, warning: int, error: int) -> None:
        self.rules.write_text(json.dumps({
            "max_lines_per_file": {"enabled": True, "warning": warning, "error": error},
        }), encoding="utf-8")


@pytest.fixture
def python_cache_project(
    git_checkout: GitCheckout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> PythonCacheProject:
    source = write_fixture(git_checkout.root / CHANGED_PYTHON, "value = 1\n")
    git_checkout.run("add", CHANGED_PYTHON)
    git_checkout.run("commit", "-qm", "base")
    source.write_text("value = 2\nother = 3\n", encoding="utf-8")
    monkeypatch.delenv(CHANGED_SINCE_ENV, raising=False)
    project = PythonCacheProject(git_checkout.root, tmp_path / "rules.json", tmp_path / "reports")
    project.thresholds(warning=2, error=5)
    return project


@dataclass(frozen=True)
class CliRun:
    """Observe the CLI exit, report and exact stubbed SDK commands."""

    exit_code: int
    stdout: str
    stderr: str
    commands: tuple[tuple[str, ...], ...]

    @property
    def hit(self) -> bool:
        return HIT_MARKER in self.stderr.splitlines()

    @property
    def report(self) -> dict:
        return json.loads(self.stdout)


@dataclass
class FlutterCacheProject:
    """Run cache trials without touching installed SDKs or tool settings."""

    checkout: GitCheckout
    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch
    capsys: pytest.CaptureFixture[str]
    rules: Path
    sdk: Path
    base_commit: str
    commands: list[tuple[str, ...]] = field(default_factory=list)
    on_flutter_analyze: Callable[[], object] | None = None
    flutter_exit: int = 0
    flutter_output: str = "No issues found!"

    @property
    def root(self) -> Path:
        return self.checkout.root

    @property
    def output(self) -> Path:
        return self.tmp_path / "reports"

    @property
    def baseline(self) -> Path:
        return self.rules.with_suffix(".exception_baseline.json")

    def run(
        self, *args: str, output: Path | None = None, base: Path | None = None, languages: str = "flutter",
    ) -> CliRun:
        import main

        self.commands.clear()
        self.monkeypatch.setattr(sys, "argv", [
            "main.py", "--language", languages, "--path", str(base or self.root),
            "--rules", str(self.rules), "--output", str(output or self.output), "--format", "json", *args,
        ])
        with pytest.raises(SystemExit) as exit_info:
            main.main()
        captured = self.capsys.readouterr()
        return CliRun(exit_info.value.code, captured.out, captured.err, tuple(self.commands))

    def analyze(self, command: list[str], cwd: Path | None) -> subprocess.CompletedProcess[str]:
        assert cwd is not None and cwd.is_relative_to(self.root)
        assert "analyze" in command
        self.commands.append(tuple(command))
        if "--format=json" in command:
            return subprocess.CompletedProcess(command, 0, '{"diagnostics":[]}', "")
        if self.on_flutter_analyze is not None:
            self.on_flutter_analyze()
        return subprocess.CompletedProcess(command, self.flutter_exit, self.flutter_output, "")

    def assert_hit(self, *args: str, output: Path | None = None, base: Path | None = None) -> None:
        result = self.run(*args, output=output, base=base)
        assert result.exit_code == 0, (result.stderr, result.stdout)
        assert result.stderr.splitlines() == [HIT_MARKER]
        assert not result.commands

    def assert_fresh(
        self, *args: str, output: Path | None = None, base: Path | None = None, languages: str = "flutter",
    ) -> None:
        result = self.run(*args, output=output, base=base, languages=languages)
        assert result.exit_code == 0, (result.stderr, result.stdout)
        assert not result.hit
        assert result.commands

    def proven_aged_hit(self) -> Path:
        self.assert_fresh(*CHANGED)
        output = self.clone_at_age("480-minute-trial", 480)
        self.assert_hit(*CHANGED, *LONG_AGE, output=output)
        return output

    def clone_at_age(self, label: str, minutes: int) -> Path:
        output = self.tmp_path / label
        output.mkdir()
        source = self.output / CACHE_NAME
        created_at = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original,
            closing(sqlite3.connect(output / CACHE_NAME)) as clone,
            clone,
        ):
            original.backup(clone)
            clone.execute("UPDATE cache_meta SET value = ? WHERE key = 'created_at'", (created_at.isoformat(),))
        return output


@pytest.fixture
def flutter_cache_project(
    request: pytest.FixtureRequest,
    git_checkout: GitCheckout,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> FlutterCacheProject:
    checkout = git_checkout
    root = checkout.root
    _write_flutter_package(root)
    clean = write_fixture(root / CLEAN_DART, "void main() {}\n")
    target = write_fixture(root / CHANGED_DART, "void main() {}\n")
    old_mtime_ns = 1_600_000_000_000_000_000
    os.utime(clean, ns=(old_mtime_ns, old_mtime_ns))
    checkout.run("add", ".")
    checkout.run("commit", "-qm", "base")
    base_commit = checkout.run("rev-parse", "HEAD")
    write_fixture(root / "lib/committed.dart", "void main() {}\n")
    checkout.run("add", "lib/committed.dart")
    checkout.run("commit", "-qm", "add another candidate")
    target.write_text("void main() { final unused = 1; }\n", encoding="utf-8")
    rules = write_fixture(tmp_path / "rules.json", json.dumps({
        "flutter_analyze": {"enabled": True},
        "dart_analyze": {"enabled": True},
    }))
    sdk, path_entries = _select_fixture_sdk(tmp_path, root, getattr(request, "param", "direct"))
    monkeypatch.chdir(root)
    monkeypatch.delenv(CHANGED_SINCE_ENV, raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (*path_entries, checkout.git.parent))))
    monkeypatch.setattr("rules.context.sysconfig.get_path", lambda _name: None)
    settings = Mock(spec=Settings)
    settings.get_path.return_value = None
    settings.prompt_and_save.return_value = None
    settings.set_path.side_effect = AssertionError("CLI wrote real tool settings")
    monkeypatch.setattr("settings.Settings", lambda **_kwargs: settings)
    project = FlutterCacheProject(checkout, tmp_path, monkeypatch, capsys, rules, sdk, base_commit)

    def analyze(
        _rule: BaseRule, command: list[str], cwd: Path | None = None, **_kwargs,
    ) -> subprocess.CompletedProcess[str]:
        return project.analyze(command, cwd)

    monkeypatch.setattr(BaseRule, "_run_subprocess", analyze)
    return project


def _write_flutter_package(root: Path) -> None:
    write_fixture(root / "pubspec.yaml", MANIFEST)
    write_fixture(root / "pubspec.lock", "packages: {}\n")
    write_fixture(root / "pubspec_overrides.yaml", "dependency_overrides: {}\n")
    write_fixture(root / PACKAGE_MAP, json.dumps({
        "configVersion": 2,
        "packages": [{"name": "example", "rootUri": "../", "packageUri": "lib/"}],
    }))
    write_fixture(root / "analysis_options.yaml", "include: config/relative.yaml\n")
    write_fixture(root / "config/relative.yaml", "include: package:example/shared_options.yaml\n")
    write_fixture(root / "lib/shared_options.yaml", "analyzer: {}\n")


def _select_fixture_sdk(tmp_path: Path, root: Path, layout: str) -> tuple[Path, tuple[Path, ...]]:
    if layout == "direct":
        sdk = make_flutter_sdk(tmp_path / "flutter-sdk")
        return sdk, (sdk / "bin",)

    versions_cache = tmp_path / "fvm-cache"
    sdk = make_flutter_sdk(versions_cache / "versions" / FLUTTER_VERSION)
    pin_flutter(root, cachePath=str(versions_cache))
    fvm = write_fixture(tmp_path / "fvm-bin" / FVM_BINARY, NATIVE_STUB, executable=True)
    return sdk, (fvm.parent, sdk / "bin")
