"""Process diagnostics carried by the shared dependency-audit command helpers."""

import subprocess

import pytest

from dependency_audit.command import (
    AuditToolError,
    parse_json,
    run_tool,
    run_tool_result,
)

NO_JSON = "composer audit did not return JSON"
INVALID_JSON = "composer audit returned invalid JSON"
COMPOSER_FAILURE = (
    "\r\nIn CurlDownloader.php line 407:\r\n   \r\n"
    "  curl error 7: Could not connect to server   \r\n   \r\n\r\n"
    "audit [--no-dev] [-f|--format FORMAT] [--locked]\r\n\r\n"
)


def _process(returncode: int, stdout: str, stderr: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["composer"], returncode, stdout, stderr)


@pytest.mark.parametrize("returncode", [0, 1, 100])
@pytest.mark.parametrize(
    "stdout,prefix",
    [("", NO_JSON), (" \n\t", NO_JSON), ("garbage", NO_JSON), ('{"advisories": ', INVALID_JSON)],
)
def test_parse_json_reports_exit_code_and_stderr(returncode, stdout, prefix):
    with pytest.raises(AuditToolError) as error:
        parse_json(_process(returncode, stdout, "connection refused\n"), "composer audit")

    assert str(error.value) == f"{prefix} (exit code {returncode}): connection refused"


@pytest.mark.parametrize(
    "stderr,suffix",
    [
        ("", ""),
        (" \n\t\n", ""),
        ("warning\nconnection refused\n\n  \n", ": connection refused"),
        ("first\n\tconnection\t  refused \r\n", ": connection refused"),
        ("x" * 250, ": " + "x" * 200),
        (COMPOSER_FAILURE, ": curl error 7: Could not connect to server"),
    ],
)
def test_stderr_excerpt_is_one_bounded_line_for_parse_and_exit_errors(monkeypatch, tmp_path, stderr, suffix):
    result = _process(2, "", stderr)
    with pytest.raises(AuditToolError) as parse_error:
        parse_json(result, "composer audit")
    monkeypatch.setattr("dependency_audit.command.subprocess.run", lambda *_args, **_kwargs: result)
    with pytest.raises(AuditToolError) as exit_error:
        run_tool(["composer"], tmp_path)

    assert str(parse_error.value) == f"{NO_JSON} (exit code 2){suffix}"
    assert str(exit_error.value) == f"composer exited with code 2{suffix}"


def test_parse_json_accepts_complete_arrays_and_keeps_banner_support():
    assert parse_json("[]", "composer outdated") == []
    assert parse_json('Composer banner\n{"packages": []}', "dart pub outdated") == {"packages": []}
    for text in ("", "garbage"):
        with pytest.raises(AuditToolError, match="did not return JSON"):
            parse_json(text, "composer outdated")


@pytest.mark.parametrize("text,message", [("garbage", NO_JSON), ('{"a": ', INVALID_JSON)])
def test_parse_json_keeps_plain_text_errors(text, message):
    with pytest.raises(AuditToolError) as error:
        parse_json(text, "composer audit")

    assert str(error.value) == message


@pytest.mark.parametrize(
    "stdout,expected",
    [("[]", []), ('{"a": 1}', {"a": 1}), ('Composer banner\n{"a": 1}', {"a": 1})],
)
def test_parse_json_ignores_stderr_when_process_output_is_valid(stdout, expected):
    assert parse_json(_process(1, stdout, "a warning"), "composer audit") == expected


@pytest.mark.parametrize(
    "raised,message",
    [
        (FileNotFoundError(), "composer not found"),
        (subprocess.TimeoutExpired("composer", 180), "composer timed out after 180 seconds"),
    ],
)
def test_missing_tool_and_timeout_messages_are_unchanged(monkeypatch, tmp_path, raised, message):
    def fail(*_args, **_kwargs):
        raise raised

    monkeypatch.setattr("dependency_audit.command.subprocess.run", fail)
    with pytest.raises(AuditToolError) as error:
        run_tool_result(["composer"], tmp_path)

    assert str(error.value) == message
