"""Real Intelephense coverage for external symbol-index paths."""

import inspect
import shutil
from pathlib import Path

import pytest

from logger import Logger
from models import RuleStatus
from rules.context import RuleContext
from rules.intelephense_analyze import IntelephenseAnalyzeRule


def _helper_supports_include_paths() -> bool:
    try:
        from intelephense_watcher.api import get_diagnostics
    except ImportError:
        return False
    return "include_paths" in inspect.signature(get_diagnostics).parameters


pytestmark = [
    pytest.mark.skipif(not shutil.which("intelephense"), reason="Intelephense is not installed"),
    pytest.mark.skipif(not _helper_supports_include_paths(), reason="Helper lacks include_paths"),
]


def _write(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def _project(tmp_path: Path) -> Path:
    _write(
        tmp_path / "vendor/phpunit/phpunit/src/Framework/TestCase.php",
        "<?php namespace PHPUnit\\Framework; abstract class TestCase { public function assertSame($a, $b): void {} }",
    )
    _write(tmp_path / "src/App/BaseService.php", "<?php namespace App; class BaseService { public function inherited(): string { return 'ok'; } }")
    _write(tmp_path / "src/App/HistoryService.php", "<?php namespace App; class HistoryService extends BaseService {}")
    _write(tmp_path / "src/App/Broken.php", "<?php namespace App; class Broken { public function run(): MissingDependency {} }")
    _write(
        tmp_path / "content/tests/HistoryTest.php",
        "<?php namespace Tests; use App\\HistoryService; use PHPUnit\\Framework\\TestCase; class HistoryTest extends TestCase { public function testHistory(): void { $service = new HistoryService(); $service->inherited(); $this->assertSame('ok', $service->inherited()); new UnknownThing(); } }",
    )
    return tmp_path / "content"


def _run(content: Path, config: dict, filter_files: set[str] | None = None):
    rule = IntelephenseAnalyzeRule(
        RuleContext(
            config={"min_severity": "error", "timeout": 15, **config},
            base_path=content,
            output_folder=None,
            filter_files=filter_files,
            max_errors=None,
            logger=Logger(quiet=True),
        )
    )
    from intelephense_watcher.api import get_diagnostics

    return rule._run_intelephense_check(get_diagnostics)


def test_include_paths_resolve_external_types_without_reporting_dependencies(tmp_path: Path):
    content = _project(tmp_path)
    result = _run(content, {"include_paths": ["../src", "../vendor"]})

    assert result.status == RuleStatus.OK
    messages = [violation.message for violation in result.violations]
    assert any("UnknownThing" in message for message in messages)
    assert not any(name in message for name in ("TestCase", "HistoryService", "inherited", "assertSame") for message in messages)
    assert {violation.file_path for violation in result.violations} == {"tests/HistoryTest.php"}


def test_without_include_paths_does_not_resolve_external_phpunit_type(tmp_path: Path):
    content = _project(tmp_path)
    result = _run(content, {})

    assert result.status == RuleStatus.OK
    assert any("TestCase" in violation.message for violation in result.violations)


def test_include_paths_work_with_single_file_filter(tmp_path: Path):
    content = _project(tmp_path)
    result = _run(content, {"include_paths": ["../src", "../vendor"]}, {"tests/HistoryTest.php"})

    assert result.status == RuleStatus.OK
    assert any("UnknownThing" in violation.message for violation in result.violations)
    assert {violation.file_path for violation in result.violations} == {"tests/HistoryTest.php"}
