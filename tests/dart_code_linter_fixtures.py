"""Offline Dart Code Linter fixtures shared by the CLI integration tests."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

LINTER_VERSION = "4.4.5"
FIRST = "lib/one/first.dart"
SECOND = "lib/two/nested/second.dart"
THIRD = "lib/three/third.dart"
METRICS_EXCLUDED = "lib/three/unmeasured.dart"
ANALYZER_EXCLUDED = "lib/excluded/excluded.dart"
GENERATED = "lib/generated/model.g.dart"
NATIVE_FILES = {
    "pubspec.yaml": "name: native_parity\nenvironment:\n  sdk: '>=3.0.0 <4.0.0'\n"
                    f"dev_dependencies:\n  dart_code_linter: {LINTER_VERSION}\n",
    "analysis_options.yaml": "analyzer:\n  exclude:\n    - lib/excluded/**\n"
                             "dart_code_linter:\n  metrics-exclude:\n    - lib/three/unmeasured.dart\n"
                             "  metrics:\n    technical-debt:\n      threshold: 1\n      todo-cost: 2\n",
    "lib/two/analysis_options.yaml": "dart_code_linter:\n  metrics:\n    technical-debt:\n"
                                     "      threshold: 1\n      todo-cost: 7\n",
    "lib/support.dart": "abstract class Shared {\n  int base = 1;\n  int helper(int x) => x + base;\n}\n",
    FIRST: "import '../support.dart';\n\n// TODO(test): counted as debt\n"
           "class First extends Shared {\n  int total = 0;\n  int get twice => total * 2;\n"
           "  int run(int x, int y) {\n    if (x > 0 && y > 0) {\n      return helper(x);\n    }\n"
           "    return 0;\n  }\n}\n",
    SECOND: "import '../../support.dart';\n\n// TODO(test): cost depends on the options file\n"
            "class Second extends Shared {\n  int loop(int x) {\n    for (var i = 0; i < x; i++) {\n"
            "      if (i.isEven) {\n        x += helper(i);\n      }\n    }\n    return x;\n  }\n}\n",
    THIRD: "int third(int x) => x > 1 ? x : 0;\n",
    METRICS_EXCLUDED: "int unmeasured(int x) => x > 1 ? x : 0;\n",
    ANALYZER_EXCLUDED: "int excluded(int x) => x > 1 ? x : 0;\n",
    GENERATED: "int generated(int x) => x > 1 ? x : 0;\n",
}
# A zero warning limit reports every measurement, so comparing findings compares all values.
ALL_METRICS = {
    "cyclomatic-complexity": {"warning": 0, "error": 3},
    "halstead-volume": {"warning": 0},
    "lines-of-code": {"warning": 0},
    "maintainability-index": {"warning": 1000, "error": 80},
    "maximum-nesting-level": {"warning": 0, "error": 2},
    "number-of-methods": {"warning": 0},
    "number-of-parameters": {"warning": 0},
    "source-lines-of-code": {"warning": 0},
    "technical-debt": {"warning": 0},
    "weight-of-class": {"warning": 1000},
}


def _dart_executables() -> list[str]:
    """The PATH SDK, then the newest FVM one: 4.4.5 does not resolve on older SDKs."""
    name = "dart.exe" if os.name == "nt" else "dart"
    versions = Path(os.environ.get("FVM_CACHE_PATH", Path.home() / "fvm")) / "versions"
    installed = [path for path in versions.glob(f"[0-9]*/bin/cache/dart-sdk/bin/{name}")
                 if re.fullmatch(r"\d+\.\d+\.\d+", path.relative_to(versions).parts[0])]
    newest = sorted(installed, key=lambda path: tuple(
        int(part) for part in path.relative_to(versions).parts[0].split(".")))[-1:]
    on_path = shutil.which("dart")
    return [*([on_path] if on_path else []), *map(str, newest)]


def prepare_native_package(package: Path) -> str:
    """A package with the ticket's exact linter version and an SDK that can run it."""
    for relative, source in NATIVE_FILES.items():
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    for dart in _dart_executables():
        setup = subprocess.run([dart, "pub", "get", "--offline"], cwd=package,
                               capture_output=True, text=True, timeout=40, check=False)
        if setup.returncode == 0:
            lock = yaml.safe_load((package / "pubspec.lock").read_text(encoding="utf-8"))
            assert lock["packages"]["dart_code_linter"]["version"] == LINTER_VERSION
            return dart
    pytest.skip(f"no installed Dart SDK resolves dart_code_linter {LINTER_VERSION} offline")
