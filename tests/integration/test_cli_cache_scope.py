"""CLI integration coverage for violation-cache file scope."""

import json
import os
import subprocess
import sys
from pathlib import Path

from tests.integration.conftest import HIT_MARKER, GitCheckout

ROOT = Path(__file__).resolve().parents[2]
CHANGED_SINCE_ENV = "CLI_ANALYZER_CHANGED_SINCE"


def _run_cli(
    repo: Path,
    rules: Path,
    output: Path,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "main.py"),
            "--language",
            "python",
            "--path",
            str(repo),
            "--rules",
            str(rules),
            "--only-changed",
            "--output",
            str(output),
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _make_repo(tmp_path: Path, checkout: GitCheckout) -> tuple[Path, Path, Path, str]:
    repo = checkout.root
    (repo / "ok.py").write_text("value = 1\n", encoding="utf-8")
    checkout.run("add", "ok.py")
    checkout.run("commit", "-m", "base")
    base = checkout.run("rev-parse", "HEAD")
    (repo / "big.py").write_text(
        "\n".join(f"value_{line} = {line}" for line in range(10)) + "\n",
        encoding="utf-8",
    )
    checkout.run("add", "big.py")
    checkout.run("commit", "-m", "add large file")
    (repo / "small.py").write_text("value = 2\n", encoding="utf-8")
    rules = tmp_path / "rules.json"
    rules.write_text(
        json.dumps({"max_lines_per_file": {"enabled": True, "warning": 3, "error": 5}}),
        encoding="utf-8",
    )
    return repo, rules, tmp_path / "out", base


def test_wider_filtered_run_does_not_reuse_narrow_cache(tmp_path: Path, git_checkout: GitCheckout) -> None:
    repo, rules, output, base = _make_repo(tmp_path, git_checkout)
    env = os.environ.copy()
    env.pop(CHANGED_SINCE_ENV, None)

    narrow = _run_cli(repo, rules, output, env)
    assert narrow.returncode == 0, f"stdout={narrow.stdout}\nstderr={narrow.stderr}"
    assert (output / "_violations_cache.db").exists()

    wider_env = env.copy()
    wider_env[CHANGED_SINCE_ENV] = base
    wider = _run_cli(repo, rules, output, wider_env)
    assert wider.returncode == 1, f"stdout={wider.stdout}\nstderr={wider.stderr}"
    report = (output / "line_count_report.csv").read_text(encoding="utf-8")
    assert "big.py" in report and "ERROR" in report
    assert HIT_MARKER not in wider.stderr


def test_repeat_filtered_run_uses_cache(tmp_path: Path, git_checkout: GitCheckout) -> None:
    repo, rules, output, _ = _make_repo(tmp_path, git_checkout)
    env = os.environ.copy()
    env.pop(CHANGED_SINCE_ENV, None)

    first = _run_cli(repo, rules, output, env)
    assert first.returncode == 0, f"stdout={first.stdout}\nstderr={first.stderr}"
    assert HIT_MARKER not in first.stderr

    second = _run_cli(repo, rules, output, env)
    assert second.returncode == 0, f"stdout={second.stdout}\nstderr={second.stderr}"
    assert HIT_MARKER in second.stderr
