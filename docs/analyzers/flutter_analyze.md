# Flutter Analyze

## Overview

The Flutter Analyze analyzer performs static analysis on Flutter projects using the Flutter SDK's analyze command. It checks for Flutter-specific issues, widget best practices, and Dart code problems in your Flutter application.

## Supported Languages

Flutter (Dart-based Flutter projects only).

## Dependencies

**Flutter SDK** must be installed:

- Download from: https://docs.flutter.dev/get-started/install
- The project must have Flutter as a dependency in `pubspec.yaml`

## Configuration

```json
{
  "flutter_analyze": {
    "enabled": true,
    "exclude_patterns": [
      "*.g.dart",
      "*.freezed.dart"
    ]
  }
}
```

### Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enabled` | boolean | false | Enable/disable this analyzer |
| `exclude_patterns` | array | [] | File patterns to exclude |

Note: This analyzer is disabled by default. Enable it explicitly for Flutter projects.

## Output Format

### Console
```
Running flutter analyze...
Flutter analyze found 7 issue(s)
Flutter analyze report saved to: code_analysis_results/flutter_analyze.csv
```

### CSV Output (`flutter_analyze.csv`)

| Column | Description |
|--------|-------------|
| file | Relative file path |
| line | Line number |
| column | Column number |
| severity | ERROR, WARNING, or INFO |
| code | Diagnostic code (e.g., unused_import, prefer_const_constructors) |
| message | Description of the issue |

## Severity Levels

| Severity | Description | Examples |
|----------|-------------|----------|
| ERROR | Compile-time errors | Type mismatches, undefined widgets |
| WARNING | Potential problems | Unused variables, deprecated APIs |
| INFO | Style and best practices | Const suggestions, naming conventions |

## Example Usage

```bash
# Analyze Flutter project
python main.py --language flutter --path ./lib --rules rules.json

# Filter to warnings and errors only
python main.py --language flutter --path ./lib --rules rules.json --verbosity warning

# With output folder
python main.py --language flutter --path ./lib --rules rules.json --output ./reports
```

## Project Configuration

Customize Flutter analysis in your project's `analysis_options.yaml`:

```yaml
include: package:flutter_lints/flutter.yaml

analyzer:
  exclude:
    - "**/*.g.dart"
    - "**/*.freezed.dart"
  errors:
    invalid_annotation_target: ignore

linter:
  rules:
    - prefer_const_constructors
    - prefer_const_literals_to_create_immutables
    - avoid_print
    - use_key_in_widget_constructors
```

## Flutter vs Dart Analyze

| Feature | Flutter Analyze | Dart Analyze |
|---------|-----------------|--------------|
| SDK Required | Flutter SDK | Dart SDK |
| Project Type | Flutter only | Any Dart project |
| Widget Rules | Yes | No |
| Platform Checks | Yes | No |

Use **Flutter Analyze** for Flutter projects to get Flutter-specific checks and widget best practices.

## Changed-file timing benchmark

The reproducible comparison for Media File Explorer is in [Flutter analysis benchmark](flutter_analysis_benchmark.md), with every accepted and rejected sample in [the machine-readable artifact](flutter_analysis_benchmark.json). The benchmark used a frozen app checkout and run-owned SDK, pub and analyzer caches. It did not use the CLI violation-result cache for the primary cold and warm Flutter trials.

The reusable probe `tools/measure_flutter_analysis.py` wraps the existing `main.py` entry point and records the elapsed time and result of each Flutter subprocess. Run it from the frozen app root after setting the isolated cache paths and `CLI_ANALYZER_CHANGED_SINCE` as described in the report. The regular CLI invocation remains the supported entry point; the probe adds timing evidence without changing analyzer behavior.

For the small workload, set the literal base and run:

```powershell
$env:CLI_ANALYZER_CHANGED_SINCE = '71e5244bcbd7db26de45323d3006125734be1729'
& $analyzerPython $analyzerMain --language flutter --path . --only-changed --only-analyzer flutter_analyze --rules code_analysis_rules.json --format json
& $analyzerPython $benchmarkProbe $analyzerMain $sampleTrace --language flutter --path . --only-changed --only-analyzer flutter_analyze --rules code_analysis_rules.json --format json
```

For the larger workload, use base `e88a1901b7cc127837f0a05198c609b4ae1cb5e7` and the same commands. `$analyzerPython` is the chosen compatible Python interpreter, `$analyzerMain` is the absolute path to the selected CLI checkout's `main.py`, `$benchmarkProbe` is the absolute path to `tools/measure_flutter_analysis.py`, and `$sampleTrace` is a new absolute trace path for each run. Use the same frozen app root, analyzer checkout, cache setup, rules and targets on both sides of any comparison. The manifests and cache-seed setup are recorded in the benchmark report and in `tickets/21573/measure/`.

To measure the CLI violation-result cache separately, remove `--only-analyzer flutter_analyze`, add `--output <fresh-scratch-output>`, and invoke the probe once to build the cache and again with the same output directory and a different trace path. A hit is valid only when the CLI reports a cache hit and the trace records zero Flutter subprocesses. Do not combine these cache-hit samples with warm Flutter executions: the latter still launch Flutter.

## Notes

- Executes once per analysis run (project-wide)
- Verifies Flutter dependency exists in pubspec.yaml before running
- Uses `flutter analyze` command internally
- Handles multi-line diagnostic messages
- Requires Flutter SDK in PATH or configured path
