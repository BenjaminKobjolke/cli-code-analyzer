# Dart Code Linter (Code Metrics)

## Overview

The Dart Code Linter analyzer measures code complexity metrics and maintainability indices for Dart/Flutter projects. It helps identify overly complex code, large classes, deeply nested functions, and other maintainability issues using the `dart_code_linter` package.

## Supported Languages

- Dart
- Flutter (Dart-based projects)

## Dependencies

1. **Dart SDK** must be installed
2. **dart_code_linter** package must be in `dev_dependencies`:

```yaml
dev_dependencies:
  dart_code_linter: ^1.0.0
```

Or enable `auto_install` in configuration.

## Configuration

```json
{
  "dart_code_linter": {
    "enabled": true,
    "auto_install": false,
    "analyze_path": "lib",
    "keep_report": false,
    "metrics": {
      "cyclomatic-complexity": {
        "warning": 10,
        "error": 15
      },
      "lines-of-code": {
        "warning": 0,
        "error": 0
      },
      "number-of-methods": {
        "warning": 10,
        "error": 20,
        "exceptions": [
          {
            "file": "services/preferences_service.dart",
            "warning": 70,
            "error": 80
          }
        ]
      },
      "technical-debt": {
        "warning": 10,
        "error": 50
      },
      "maintainability-index": {
        "warning": 40,
        "error": 20
      },
      "maximum-nesting-level": {
        "warning": 3,
        "error": 5
      },
      "halstead-volume": {
        "warning": 800,
        "error": 1200
      },
      "source-lines-of-code": {
        "warning": 0,
        "error": 0
      }
    }
  }
}
```

### Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enabled` | boolean | true | Enable/disable this analyzer |
| `auto_install` | boolean | false | Auto-install dart_code_linter if missing |
| `analyze_path` | string | "lib" | Directory to analyze |
| `keep_report` | boolean | false | Keep intermediate JSON report |
| `metrics` | object | {} | Metric threshold configurations |

## Filtered runs

Both `--only-changed` and `--file` run this rule. The analyzer selects existing Dart files that
survive the configured exclusions and fall inside `analyze_path`, then passes the smallest
non-overlapping parent folders containing those files to `dart_code_linter`. It does not pass
individual Dart files because dart_code_linter 4.4.5 on Windows accepted a file argument without
processing it. A selected file directly under `lib` therefore scans the whole `lib` tree.

Only report records for selected files become findings or update exception-baseline entries;
unchanged neighbors scanned in the same folder and files outside the selected scope stay untouched.
If the filtered set has no Dart file under `analyze_path`, the rule succeeds without resolving or
installing the tool or creating a report directory. Unfiltered runs keep the existing single
`analyze_path` target. Severity filtering and the configured report cap still apply. The result
cache records the requested file set, not every file the linter folder scan visited.

Folder scans can provide less speedup than expected when a selected file shares a large parent
directory. Run the full analyzer after broad changes to analysis options, imports, or project
configuration. The 4.4.5 measurement already available showed matching cyclomatic values for
2,412 functions in `lib/widgets`; it did not measure every metric. This implementation's native
parity coverage is recorded by the integration test when its Dart toolchain precondition is met.

### Metric Configuration

Each metric supports:
- `warning`: Threshold for warning severity
- `error`: Threshold for error severity
- `exceptions`: File-specific threshold overrides

Set both `warning` and `error` to `0` to disable a metric.

## Supported Metrics

| Metric | Description | Default Behavior |
|--------|-------------|------------------|
| `cyclomatic-complexity` | Number of independent code paths | Higher = worse |
| `lines-of-code` | Total lines per function | Higher = worse |
| `number-of-methods` | Methods per class | Higher = worse |
| `technical-debt` | Estimated maintenance cost (minutes) | Higher = worse |
| `maintainability-index` | Code maintainability score (0-100) | **Lower = worse** |
| `maximum-nesting-level` | Deepest control structure nesting | Higher = worse |
| `halstead-volume` | Code volume based on operators/operands | Higher = worse |
| `source-lines-of-code` | Physical lines excluding comments | Higher = worse |
| `weight-of-class` | Class complexity weight | **Lower = worse** |

### Inverse Metrics

Some metrics are "inverse" - lower values are worse:
- `maintainability-index`: Score of 100 is best, 0 is worst
- `weight-of-class`: Higher cohesion is better

For inverse metrics, the error threshold should be **lower** than the warning threshold:
```json
{
  "maintainability-index": {
    "warning": 40,
    "error": 20
  }
}
```

### File-Specific Exceptions

Override thresholds for specific files:

```json
{
  "number-of-methods": {
    "warning": 10,
    "error": 20,
    "exceptions": [
      {
        "file": "services/large_service.dart",
        "warning": 50,
        "error": 60
      },
      {
        "file": "**/generated/*.dart",
        "warning": 100,
        "error": 150
      }
    ]
  }
}
```

## Output Format

### Console

Each executed batch logs its effective targets, subprocess time, and the number of files
present in its validated report. This changed-file run selected one Dart file and scanned
its parent directory. The report also included an unchanged neighbor.

```
Checking dart_code_linter metrics...
Dart Code Linter start batch=1/1 selected=1 fallback=no package=. targets=1 [lib/widgets]
Dart Code Linter done batch=1/1 selected=1 fallback=no elapsed=0.420s exit=0 report_files=2 package=. targets=1 [lib/widgets]
Dart Code Linter found 1 metric violation(s)
```

If the narrowed report omits a selected file, the analyzer retries the configured directory.
The retry reports `fallback=yes`. An initial scan of all `lib`, such as when a selected file
sits directly under `lib`, reports `fallback=no`.

```
Dart Code Linter start batch=1/1 selected=1 fallback=no package=. targets=1 [lib/widgets]
Dart Code Linter done batch=1/1 selected=1 fallback=no elapsed=0.120s exit=0 report_files=unavailable package=. targets=1 [lib/widgets]
Selected files are missing from the folder report. Retrying the configured directory.
Dart Code Linter start batch=1/1 selected=1 fallback=yes package=. targets=1 [lib]
Dart Code Linter done batch=1/1 selected=1 fallback=yes elapsed=2.350s exit=0 report_files=143 package=. targets=1 [lib]
```

`selected` counts the files in the filtered package scope after excluding generated files and
files outside `analyze_path`. It covers the whole selection across batches and retries.
Unfiltered runs show `selected=all`. Each `targets` count applies to that batch. The package
is relative to the analysis root (`.` for the root package), and targets are relative to the
package. Long paths or target lists end with `...` within the 200-character line limit.
Paths that cannot be made relative appear as `<relative unavailable>`.

`report_files` counts distinct canonical file paths in that batch's validated report before
selection. Multiple spellings of the same path count once within the batch. The count includes
unchanged files in the report. Finding selection still uses the selected files. The count covers
only files represented by report records. A validated empty report shows `report_files=0`.
Missing or unvalidated reports show `report_files=unavailable`, including a blank narrowed
report that triggers the retry. Each retry has its own count.

The completion line appears after the report validation attempt. `elapsed` measures only the
subprocess call in seconds, including startup and wait. `done` means the subprocess exited
with an accepted code. A launch or subprocess error appears as `failed` with its exit status
or `exit=error` if there is no status.

The summaries appear on uncached runs that execute the linter and follow the existing
`--file` and JSON quiet modes. In Tickets Watcher, look under **Longest waits** in the
first-pass `checks/code-quality-timing.md` trace. The watcher retains the longest waits and
their surrounding lines, so fast batches may be absent from the trace. The Watcher's measured
wait can include report validation. The batch's `elapsed` excludes validation and cleanup.

### CSV Output (`dart_code_linter.csv`)

| Column | Description |
|--------|-------------|
| file_path | Relative file path |
| metric | Metric name |
| value | Actual metric value |
| threshold | Threshold that was exceeded |
| severity | WARNING or ERROR |
| context | Scope (file, class name, function name) |

## Severity Levels

- **WARNING**: Metric exceeds warning threshold
- **ERROR**: Metric exceeds error threshold

## Example Usage

```bash
# Analyze Dart project metrics
python main.py --language dart --path ./lib --rules rules.json

# Auto-install dart_code_linter if missing
# (requires auto_install: true in config)
python main.py --language dart --path ./lib --rules rules.json

# Keep intermediate report for debugging
# (requires keep_report: true in config)
python main.py --language dart --path ./lib --rules rules.json --output ./reports
```

## Notes

- Analyzes metrics at file, class, and function levels
- Requires `pubspec.yaml` with dart_code_linter in `dev_dependencies` for each analyzed package. When the selected root has no pubspec, package manifests are discovered below it and each package is checked; a package missing the dependency fails the analyzer and is named in the message.
- Generates fresh intermediate reports per folder batch (cleaned up by default)
- Uses `dart run dart_code_linter:metrics analyze` internally
