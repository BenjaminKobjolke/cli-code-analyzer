"""Windows installer checks must run before the virtual environment is created."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL_TIMEOUT_SECONDS = 15

pytestmark = pytest.mark.skipif(os.name != "nt", reason="install.bat requires Windows")


def _run_installer(
    tmp_path: Path,
    version_info: tuple[int, int, int, str, int],
    *,
    fail_version_check: bool = False,
) -> tuple[subprocess.CompletedProcess[str], list[str], Path]:
    workspace = tmp_path / "install directory with spaces"
    workspace.mkdir()
    shutil.copyfile(ROOT / "install.bat", workspace / "install.bat")

    shim_dir = tmp_path / "command shims"
    shim_dir.mkdir()
    operation_log = tmp_path / "operations.txt"
    command_log = tmp_path / "python-command.txt"
    activate_stub = tmp_path / "activate-stub.bat"
    activate_stub.write_text(
        '@echo off\necho activate>>"%INSTALLER_TEST_LOG%"\n', encoding="utf-8"
    )

    real_python = Path(shutil.which("python") or "")
    assert real_python.is_file(), "The test Python interpreter is not available on PATH"
    version_hook = tmp_path / "python-version-hook"
    version_hook.mkdir()
    (version_hook / "sitecustomize.py").write_text(
        f"import sys\nsys.version_info = {version_info!r}\n", encoding="utf-8"
    )

    python_shim = shim_dir / "python.bat"
    python_shim.write_text(
        "@echo off\n"
        'if "%~1"=="-c" goto version_check\n'
        'if "%~1"=="-m" if "%~2"=="venv" goto create_venv\n'
        "exit /b 99\n"
        ":version_check\n"
        'echo check>>"%INSTALLER_TEST_LOG%"\n'
        'echo %*>>"%INSTALLER_PYTHON_COMMAND_LOG%"\n'
        'if "%INSTALLER_FAIL_VERSION_CHECK%"=="1" exit /b 17\n'
        '"%INSTALLER_REAL_PYTHON%" %*\n'
        "exit /b %errorlevel%\n"
        ":create_venv\n"
        'echo venv>>"%INSTALLER_TEST_LOG%"\n'
        'if not exist "venv\\Scripts" mkdir "venv\\Scripts"\n'
        'copy /y "%INSTALLER_ACTIVATE_STUB%" "venv\\Scripts\\activate.bat" >nul\n'
        "exit /b 0\n",
        encoding="utf-8",
    )
    (shim_dir / "pip.bat").write_text(
        '@echo off\necho pip>>"%INSTALLER_TEST_LOG%"\nexit /b 0\n', encoding="utf-8"
    )

    environment = os.environ.copy()
    environment.update(
        {
            "PATH": str(shim_dir) + os.pathsep + environment.get("PATH", ""),
            "PYTHONPATH": str(version_hook),
            "INSTALLER_REAL_PYTHON": str(real_python),
            "INSTALLER_TEST_LOG": str(operation_log),
            "INSTALLER_PYTHON_COMMAND_LOG": str(command_log),
            "INSTALLER_ACTIVATE_STUB": str(activate_stub),
            "INSTALLER_FAIL_VERSION_CHECK": "1" if fail_version_check else "0",
        }
    )
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "install.bat"],
        cwd=workspace,
        env=environment,
        capture_output=True,
        text=True,
        timeout=INSTALL_TIMEOUT_SECONDS,
        check=False,
    )
    operations = operation_log.read_text(encoding="utf-8").splitlines() if operation_log.exists() else []
    command = command_log.read_text(encoding="utf-8") if command_log.exists() else ""
    if command:
        assert "sys.version_info < (3, 11)" in command
    return result, operations, workspace


def test_install_rejects_python_below_311_before_creating_environment(tmp_path: Path) -> None:
    result, operations, workspace = _run_installer(tmp_path, (3, 10, 11, "final", 0))

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Python 3.11 or newer is required" in output
    assert "Installation complete!" not in output
    assert operations == ["check"]
    assert not (workspace / "venv").exists()


@pytest.mark.parametrize(
    "version_info",
    [(3, 11, 0, "final", 0), (3, 14, 0, "final", 0)],
)
def test_install_accepts_python_311_or_newer_and_completes_steps(
    tmp_path: Path, version_info: tuple[int, int, int, str, int]
) -> None:
    result, operations, workspace = _run_installer(tmp_path, version_info)

    assert result.returncode == 0, result.stdout + result.stderr
    assert operations == ["check", "venv", "activate", "pip"]
    assert "Installation complete!" in result.stdout
    assert (workspace / "venv" / "Scripts" / "activate.bat").is_file()


def test_install_stops_when_python_version_check_fails_to_run(tmp_path: Path) -> None:
    result, operations, workspace = _run_installer(
        tmp_path, (3, 14, 0, "final", 0), fail_version_check=True
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Python 3.11 or newer is required" in output
    assert "Installation complete!" not in output
    assert operations == ["check"]
    assert not (workspace / "venv").exists()
