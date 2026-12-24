"""Record Flutter subprocess timings while executing the unchanged CLI entry point."""

import argparse
import json
import runpy
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter


@dataclass
class CommandSample:
    argv: list[str]
    cwd: str
    seconds: float = 0.0
    returncode: int | None = None
    error: str | None = None
    stdout: str = ""
    stderr: str = ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("cli_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    entry = args.entry.resolve(strict=True)
    trace = args.trace.resolve()
    sys.path.insert(0, str(entry.parent))
    from rules.flutter_analyze import FlutterAnalyzeRule

    original = FlutterAnalyzeRule._run_subprocess
    samples: list[CommandSample] = []

    def record(
        rule: FlutterAnalyzeRule,
        cmd: list[str],
        cwd: Path | None = None,
        timeout: int = 300,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        sample = CommandSample(list(cmd), str(cwd or Path.cwd()))
        samples.append(sample)
        start = perf_counter()
        try:
            result = original(rule, cmd, cwd, timeout, env)
        except (OSError, subprocess.SubprocessError) as error:
            sample.error = type(error).__name__
            raise
        else:
            sample.returncode = result.returncode
            sample.stdout = result.stdout
            sample.stderr = result.stderr
            return result
        finally:
            sample.seconds = perf_counter() - start

    with trace.open("x", encoding="utf-8") as output:
        FlutterAnalyzeRule._run_subprocess = record
        sys.argv = [str(entry), *args.cli_args]
        start = perf_counter()
        try:
            runpy.run_path(str(entry), run_name="__main__")
        finally:
            seconds = perf_counter() - start
            FlutterAnalyzeRule._run_subprocess = original
            json.dump(
                {"cli_seconds": seconds, "commands": [asdict(sample) for sample in samples]},
                output,
                indent=2,
            )
            output.write("\n")


if __name__ == "__main__":
    main()
