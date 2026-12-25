"""Bounded, non-interactive subprocess helpers for dependency tools."""

import json
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

MAX_STDERR_EXCERPT = 200
# Composer ends its errors with a usage line such as "audit [--no-dev] [--locked]".
COMPOSER_USAGE = re.compile(r"[\w:-]+ \[-")


class AuditToolError(RuntimeError):
    """A tool could not be resolved or returned unusable output."""


def resolve_tool(name: str) -> str:
    """Resolve an executable on PATH without prompting."""
    executable = shutil.which(name)
    if executable is None:
        raise AuditToolError(f"{name} not found")
    return executable


def _stderr_suffix(result: subprocess.CompletedProcess[str]) -> str:
    """Return the last meaningful stderr line as a bounded message suffix."""
    lines = [" ".join(line.split()) for line in result.stderr.splitlines()]
    detail = [line for line in lines if line and not COMPOSER_USAGE.match(line)]
    return f": {detail[-1][:MAX_STDERR_EXCERPT]}" if detail else ""


def run_tool_result(
    cmd: Sequence[str], cwd: Path, accepted: tuple[int, ...] = (0,)
) -> subprocess.CompletedProcess[str]:
    """Run a tool with a finite timeout and return its full process result."""
    environment = os.environ.copy()
    environment["COMPOSER_NO_INTERACTION"] = "1"
    # Composer wraps errors at the terminal width, which would cut the reported line.
    environment["COLUMNS"] = "1000"
    try:
        result = subprocess.run(
            list(cmd), cwd=cwd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180,
            stdin=subprocess.DEVNULL, env=environment, check=False,
        )
    except FileNotFoundError as error:
        raise AuditToolError(f"{cmd[0]} not found") from error
    except subprocess.TimeoutExpired as error:
        raise AuditToolError(f"{Path(cmd[0]).name} timed out after 180 seconds") from error
    if result.returncode not in accepted:
        raise AuditToolError(
            f"{Path(cmd[0]).name} exited with code {result.returncode}{_stderr_suffix(result)}"
        )
    return result


def run_tool(
    cmd: Sequence[str], cwd: Path, accepted: tuple[int, ...] = (0,)
) -> str:
    """Run a tool with a finite timeout and return stdout."""
    return run_tool_result(cmd, cwd, accepted).stdout


def parse_json(source: str | subprocess.CompletedProcess[str], tool: str) -> object:
    """Parse complete JSON or an object following a tool's text banner.

    Errors for a completed process also name its exit code and stderr.
    """
    if isinstance(source, str):
        text, diagnostics = source, ""
    else:
        text = source.stdout
        diagnostics = f" (exit code {source.returncode}){_stderr_suffix(source)}"
    stripped = text.strip()
    if stripped:
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    if start < 0:
        raise AuditToolError(f"{tool} did not return JSON{diagnostics}")
    try:
        return json.loads(text[start:])
    except json.JSONDecodeError as error:
        raise AuditToolError(f"{tool} returned invalid JSON{diagnostics}") from error
