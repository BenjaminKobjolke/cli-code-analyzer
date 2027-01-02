# CLI Code Analyzer

A flexible command-line tool for analyzing code files based on configurable rules. Specifically designed for AI-generated code to ensure quality and maintainability.

## Features

- **Multi-language support**: Supports Flutter/Dart, Python, PHP, C#, JavaScript/TypeScript, Svelte, AutoHotkey, Kotlin, Arduino/C++, and shared API contract JSON
- **Multi-language analysis**: Analyze multiple languages in a single run via space-separated or comma-separated arguments
- **Language aliases**: Shorthand aliases for convenience (`dart` for flutter, `ts`/`js` for javascript, `py` for python, `cs` for csharp, `ahk` for autohotkey, `kt` for kotlin, `json` for contract, `arduino`/`ino`/`c++` for cpp)
- **Configurable rules**: Define custom rules via JSON configuration
- **Multiple output formats**: Minimal, normal, and verbose output modes
- **File export capability**: Save analysis reports to files for CI/CD integration
- **Severity filtering**: Filter violations by error or warning levels
- **Line count rules**: Check maximum lines per file with warning and error thresholds
- **Exception growth tracking**: Warn when excepted files or Ruff-suppressed Python complexity grows beyond its committed baseline; enabled by default and configurable per rules file ([details](docs/analyzers/exception_growth.md))
- **Duplicate code detection**: Integrated [PMD](https://pmd.github.io/) CPD for finding copy-paste code across projects
- **Similar code detection**: PMD CPD with identifier/literal normalization to find structurally similar code where variables or constants were renamed
- **Flutter/Dart static analysis**: Integrated `dart analyze --fatal-infos` for comprehensive Dart code analysis with severity mapping (info/warning/error)
- **Flutter analyze**: Integrated `flutter analyze` for Flutter-specific code analysis with text output parsing
- **Dart code metrics**: Integrated [dart_code_linter](https://pub.dev/packages/dart_code_linter) for advanced metrics (cyclomatic complexity, maintainability index, technical debt, etc.)
- **Python linting**: Integrated [Ruff](https://docs.astral.sh/ruff/) for fast Python linting with 800+ rules
- **Python structural analysis**: Integrated [pyscn](https://github.com/ludo-technologies/pyscn) for cyclomatic complexity, CFG-based dead code detection, class coupling (CBO), and circular dependency detection
- **Kotlin function metrics**: Uses lizard to check Kotlin function complexity, length, and parameter count without an external Kotlin toolchain
- **Contract validation**: Checks JSON syntax and validates sorted, unique enum values and required metadata in shared contract `enums.json` files
- **ESLint integration**: Integrated [ESLint](https://eslint.org/) for JavaScript/TypeScript linting with auto-detection of Svelte projects
- **Svelte type checking**: Integrated [svelte-check](https://github.com/sveltejs/language-tools/tree/master/packages/svelte-check) for Svelte/TypeScript type checking with configurable compiler warning suppression
- **TypeScript type checking**: Integrated `tsc --noEmit` for project-wide TypeScript type checking with error code filtering
- **Dart project hygiene**: Unused files, unused dependencies, unused code, missing `dispose()` calls, architecture import rules, test coverage and CRAP score (complexity x coverage); package-aware rules run once per package in rootless workspaces
- **Unused dependency detection**: Checks declared package use for Dart/Flutter, PHP, Python, JavaScript, TypeScript, and Svelte; see the [configuration and ecosystem limits](docs/analyzers/unused_dependencies.md)
- **Python test metrics**: Test coverage (coverage.py + pytest) and per-function CRAP score
- **PHP analysis**: [PHPStan](https://phpstan.org/), [PHP-CS-Fixer](https://cs.symfony.com/), [Intelephense](https://intelephense.com/) diagnostics, [PHPMD](https://phpmd.org/) and lizard-based function quality metrics; with `--only-changed`, PHPStan, PHP-CS-Fixer and Intelephense run only on the changed files
- **C# analysis**: Compiler and analyzer diagnostics from `dotnet build` via `dotnet_analyze`
- **Pattern scanning**: [Semgrep](https://semgrep.dev/) rules for Python, JavaScript/TypeScript, Svelte, PHP, C# and Dart
- **Coupling checks**: `graphify_fanout` flags files with too many outgoing dependencies, using a graphify `graphify-out/graph.json`
- **Dependency audit**: `--audit-dependencies` reports known advisories and outdated direct dependencies from lock files (pub, Composer, pip/uv)
- **Most complex function**: `--most-complex-function` reports the highest-complexity function from a list of changed files as JSON
- **Auto-fix support**: Automatically fix Python issues using Ruff with `ruff_fixer.py`, PHP with `php_fixer.py`, Dart/Flutter with `dart_fixer.py` (`dart fix --apply`)
- **Language-specific exclusions**: Automatically exclude generated files (e.g., `**.g.dart`, `**.freezed.dart`)
- **Relative path display**: Clean, readable output with relative file paths
- **JSON output**: Machine-readable JSON output format via `--format json`
- **Violation cache**: Replays findings from successful runs with `--output` while the analysis inputs, requested scope, and cache age allow reuse. See [Violation Cache](#violation-cache).
- **Quiet file mode**: `--file` suppresses all progress output, showing only results
- **Git-aware mode**: `--only-changed` reports violations only for files new or modified vs git `HEAD` (includes untracked, skips deletes) — ideal for iterating on a feature branch or AI-assisted post-implementation checks
- **Single-analyzer runs**: `--only-analyzer` runs just the named analyzer(s) from `--rules` for a run, skipping every other enabled rule

## Documentation

- Per-language setup: [docs/setup/](docs/setup/) (Flutter, Python, PHP, WordPress, C#, JavaScript/TypeScript, Svelte, Kotlin, Contract JSON, AutoHotkey, Arduino/C++)
- Per-analyzer configuration and output: [docs/analyzers/](docs/analyzers/)
- Exception growth tracking: [baseline, supported exceptions, and configuration](docs/analyzers/exception_growth.md)
- Contract setup: [docs/setup/CONTRACT.md](docs/setup/CONTRACT.md); enum analyzer: [docs/analyzers/contract_enums.md](docs/analyzers/contract_enums.md)
- `rules.json` reference: [docs/RULES_JSON.md](docs/RULES_JSON.md)
- List analyzers per language: `python main.py --list-analyzers all`

## Installation

1. Clone the repository:
```bash
git clone https://github.com/BenjaminKobjolke/cli-code-analyzer.git
cd cli-code-analyzer
```

2. Install Python dependencies (Python 3.11+ required):
```bash
# On Windows
install.bat

# On Linux/Mac
pip install -r requirements.txt
```
The Windows installer checks the Python selected on `PATH` before creating the virtual environment and stops with instructions if it is older than 3.11 or cannot run the check.

3. Activate the virtual environment (required before each use):
```bash
# On Windows
activate_environment.bat

# On Linux/Mac
source venv/bin/activate
```

4. (Optional) Install PMD for duplicate code detection:
   - Download PMD from [https://pmd.github.io/](https://pmd.github.io/)
   - Extract to a location on your system
   - The analyzer will prompt for the path to `pmd.bat` on first use

5. (Optional) Install Flutter/Dart SDK for Dart analysis:
   - Download Flutter SDK from [https://docs.flutter.dev/get-started/install](https://docs.flutter.dev/get-started/install)
   - Ensure `dart` is in your PATH, or the analyzer will prompt for the path on first use

## Usage

**Important:** Always activate the virtual environment before running the analyzer:
```bash
# On Windows
activate_environment.bat

# On Linux/Mac
source venv/bin/activate
```

### Basic Command Structure

```bash
python main.py --language <language> --path <path> [options]
```

### Command Line Arguments

| Argument | Short | Required | Default | Description |
|----------|-------|----------|---------|-------------|
| `--language` | `-l` | Yes | - | Language(s) to analyze: `flutter`, `python`, `php`, `csharp`, `javascript`, `svelte`, `autohotkey`, `kotlin`, `contract`, `cpp`. Supports multiple languages (space-separated or comma-separated). Aliases: `dart`, `ts`, `js`, `py`, `cs`, `ahk`, `kt`, `json`, `arduino`, `ino`, `c++` |
| `--path` | `-p` | Yes | - | Path to the code directory (analyzes recursively) or single file to analyze |
| `--rules` | `-r` | No | `rules.json` | Path to the rules JSON configuration file |
| `--verbosity` | `-v` | No | `normal` | Output verbosity level: `minimal`, `normal`, or `verbose` |
| `--output` | `-o` | No | - | Path to output folder for reports. If set, saves reports to files (one CSV per analyzer) instead of console output. Previous reports in the folder are removed first |
| `--loglevel` | `-L` | No | `all` | Filter violations by severity: `error`, `warning`, or `all` |
| `--maxamountoferrors` | `-m` | No | unlimited | Maximum number of violations to include in reports. When exceeded, keeps the largest violations (e.g., duplicates with most lines) |
| `--file` | `-F` | No | - | Filter violations to a single file (requires `--path`). Configured global and `max_lines_per_file` excludes apply; an excluded file is reported as excluded and skipped. Defaults `--maxamountoferrors` to 5. Suppresses progress output. |
| `--only-changed` | | No | off | Analyze only files new or modified in git vs HEAD (includes untracked, skips deletes). Configured `global_exclude_paths` and `max_lines_per_file` excludes apply to discovery, and each tool's `exclude_paths` / `exclude_patterns` apply to its scoped file list. Set `CLI_ANALYZER_CHANGED_SINCE=<commit>` to also include files changed since a commit. Requires `--path` inside a git repo. Mutually exclusive with `--file`. Defaults `--maxamountoferrors` to 5. |
| `--fail-on-warnings` | | No | off | Exit 1 when the report includes a WARNING or ERROR after `--loglevel` filtering. INFO never fails the run. |
| `--list-files` | `-f` | No | off | List all analyzed file paths after analysis |
| `--list-analyzers` | `-a` | No | - | List available analyzers for a language (or all) |
| `--format` | | No | `text` | Output format: `text` (default) or `json` |
| `--build-cache` | | No | off | Build a violation cache in the output folder for fast `--file` queries. Requires `--output`. |
| `--cache-max-age` | | No | `60` | Maximum age in minutes for reusing a cache with matching inputs and scope |
| `--only-analyzer` | | No | - | Run only the named analyzer(s) from `--rules`, skipping every other enabled rule for this run (space- or comma-separated). Names match `rules.json` keys / `--list-analyzers` output. Disables the violation cache; mutually exclusive with `--build-cache`. |
| `--fail-on-findings` | | No | off | Exit 1 when the report lists any violation — ERROR, WARNING or INFO — after `--loglevel` filtering. Without it only errors and tool failures exit 1. |
| `--audit-dependencies` | | No | off | Audit root dependency lock files for known advisories and outdated direct dependencies; prints JSON without changing the checkout. Requires `--path`. |
| `--most-complex-function` | | No | off | Report the highest cyclomatic-complexity function from the files in `--files-from` as JSON. Requires `--path` and `--files-from`. |
| `--files-from` | | No | - | UTF-8 text file with one project-relative source path per line; requires `--most-complex-function`. |
| `--diff-base` | | No | - | With `--most-complex-function`, count only functions touched since this commit. New files count in full. |

## JSON Output

Contract repositories can be checked with `--language contract` (or its `json` alias). The
language discovers `.json` files and validates enum entries in `enums.json` (`.json` → `contract`);
see the
[contract setup guide](docs/setup/CONTRACT.md) and [`contract_enums` analyzer](docs/analyzers/contract_enums.md).

Use `--format json` to get machine-readable output:

```bash
python main.py --language python --path ./src --format json
```

Output:
```json
{
  "violations": [
    {
      "file_path": "src/app.py",
      "rule_name": "ruff_analyze",
      "severity": "ERROR",
      "message": "F401: `os` imported but unused",
      "line": 1,
      "column": 1
    }
  ],
  "summary": {
    "total": 1,
    "errors": 1,
    "warnings": 0,
    "infos": 0
  }
}
```

## Dependency Security Audit

Each advisory also includes `release_status` (`available`, `unreleased`, or `unknown`),
`available_version`, and `release_reason`. `available` names a published stable version
shown unaffected by that advisory; `unreleased` means no newer unaffected stable version
was found; `unknown` means the evidence was incomplete or a check failed. The existing
`fixed` and direct-dependency `outdated` fields do not prove that a safe release is available.
Evidence is per advisory and uses public registries only. The audit contacts `api.osv.dev`,
`pypi.org`, `repo.packagist.org`, and `pub.dev`, sending package names and, for OSV, installed
versions. Release checks have a 45-second per-ecosystem limit. Failed release checks remain
visible as `unknown` and do not add entries to `errors`. Dart also reports affected packages
that are already on their latest version.

Run the standalone audit against a checkout:

```bash
D:\GIT\BenjaminKobjolke\cli-code-analyzer\venv\Scripts\python.exe D:\GIT\BenjaminKobjolke\cli-code-analyzer\main.py --audit-dependencies --path <checkout>
```

The command detects `uv.lock`, `composer.lock`, and `pubspec.lock` in the checkout root. It uses
`uv` and `uvx` with `pip-audit` for Python, `composer` for PHP, and `dart` or `flutter` for Dart
and Flutter. FVM-pinned checkouts (`.fvmrc` or `.fvm/`) use `fvm flutter` or `fvm dart` when `fvm`
is on PATH; a Composer project with no packages reports no advisories or outdated packages.
Advisory details for pub packages require network access to pub.dev. A missing or failed tool is
reported for its stack while other detected stacks continue. A checkout without these lock files
returns empty lists.

Stdout contains only JSON with `advisories`, `outdated`, and `errors` arrays. Advisory entries
include ecosystem, package, installed and fixed versions, id, summary, and URL; `fixed` is null
when no fixed version is known. Outdated entries include ecosystem, package, installed version,
and latest version. Error entries include ecosystem and message. The command returns 0 after
printing JSON, including when a stack reports an error; it returns 2 when the path is missing or
is not a directory. It writes no files into the checkout.

When Composer's advisory check or `pip-audit` prints no usable JSON, the error message names the
exit code and the last meaningful stderr line, as one line of at most 200 characters, for example
`composer audit did not return JSON (exit code 1): connection refused`. With an empty stderr the
message ends after the exit code. Only the message text varies; the JSON shape stays the same.

## Most Complex Function

Report the single function with the highest cyclomatic complexity in a list of changed source
files. Paths in the input list and JSON output are relative to `--path`, use forward slashes, and
the function line range is 1-based and inclusive.

```bash
python main.py --most-complex-function --path <checkout> --files-from changed-files.txt
python main.py --most-complex-function --path <checkout> --files-from changed-files.txt --diff-base <commit>
```

`changed-files.txt` is UTF-8 text with one relative path per line. Blank lines and duplicate paths
are ignored, backslashes are normalized, and missing, unsupported, or outside paths are skipped.
Supported extensions and output language names are:

| Extensions | Language |
| --- | --- |
| `.py` | `python` |
| `.dart` | `dart` |
| `.php` | `php` |
| `.js`, `.mjs`, `.cjs`, `.jsx` | `javascript` |
| `.ts`, `.tsx` | `typescript` |
| `.cs` | `csharp` |
| `.kt`, `.kts` | `kotlin` |
| `.svelte` | `svelte` |
| `.ahk` | `autohotkey` |
| `.ino`, `.cpp`, `.h`, `.hpp`, `.c`, `.cc` | `cpp` |

The JSON object has a `function` (or `null`) and an `errors` array. A function includes `file_path`,
`function_name`, `language`, `start_line`, `end_line`, and integer `complexity`; for example:

```json
{
  "function": {
    "file_path": "src/app/service.py",
    "function_name": "Service.handle",
    "language": "python",
    "start_line": 120,
    "end_line": 185,
    "complexity": 17
  },
  "errors": []
}
```

Ties select the earliest input file, then the function with the lowest start line. Without
`--diff-base`, every function in each listed file is eligible. With `--diff-base`, only functions
whose line range contains a changed line are eligible; deletion-only changes touch the line where
the deletion occurred. New or untracked files count in full, and unchanged files contribute no
function. The command prints JSON only to stdout and returns 0 even when no function is found or a
language error is reported. Invalid arguments, an unreadable list, an invalid commit, a missing Git
executable, or a path outside a Git repository return 2 with the error on stderr. Install lizard
through the project's dependencies with `pip install -r requirements.txt`.

Known parser limits: Dart arrow-bodied members are not detected; AutoHotkey hotkeys and labels are
not functions, and its comment and keyword normalization is regex-based; Python and TypeScript
function names do not include their class name.

Kotlin lambdas that declare parameters with `->` are reported as their own `(anonymous)` function,
ending at the lambda's closing brace. Lambdas without `->` (such as those using `it`) still count
toward the enclosing function. See
[`docs/setup/KOTLIN.md`](docs/setup/KOTLIN.md) and
[`docs/analyzers/kotlin_complexity.md`](docs/analyzers/kotlin_complexity.md) for setup and thresholds.

## Violation Cache

With `--output`, the analyzer stores findings in `_violations_cache.db`. A cache hit replays the saved diagnostics, including duplicate findings and function details, and applies the current command's reporting and exit policy.

### Automatic caching

Successful runs save results when the analysis inputs remain stable. Running the same command again can reuse those results directly.

```bash
# First run: full analysis, results saved to cache
python main.py --language python --path ./src --output ./reports

# Second run (no source changes, within cache-max-age): loaded from cache
python main.py --language python --path ./src --output ./reports

# After editing/adding/removing a source file: cache is stale, fresh analysis runs
```

### Fast single-file queries

Use `--file` to query violations for a specific file from the cache:

```bash
python main.py --language python --path ./src --output ./reports --file src/app.py
python main.py --language python --path ./src --output ./reports --file src/app.py --format json
```

The analyzer checks the requested file when it cannot reuse a saved result. A cache hit prints `Using cached results (no fresh analysis)` to stderr, including in quiet and JSON modes.

### Explicit cache build

Use `--build-cache` to build the cache and exit without reporting:

```bash
python main.py --language python --path ./src --output ./reports --build-cache
```

### When results can be reused

- The cache expires after 60 minutes by default. `--cache-max-age` changes the time limit. Input and scope checks apply at every age.
- Reuse requires the same analysis root, languages, rules file location and contents, production analyzer code, and analysis-time log-level override. The analyzer checks the path, contents, and modification time of every discovered source file, including files outside the requested scope. The companion exception baseline is checked when exception growth tracking is enabled.
- Flutter runs also check the applicable `pubspec.yaml`, `pubspec.lock`, `pubspec_overrides.yaml`, and `.dart_tool/package_config.json`. This includes the effective `analysis_options.yaml` files in parent, package, and nested contexts and their transitive local and `package:` includes. Creating or removing an optional file can invalidate reuse.
- Flutter and Dart SDK checks follow the enabled rules' tool selection. They cover supported direct installations and FVM pins, selectors and links, resolved launchers and binaries, and installed SDK version and revision evidence. The cache check reads these inputs without running tools or prompting.
- A scoped result can answer a covered subset when the rule scope and finding limits permit equivalent replay. Full results can also answer eligible scoped requests, with whole-project-only findings omitted. Changes in scope or limits can require a fresh run when a rule depends on the selected files or may have capped its findings. `--only-analyzer` bypasses the cache.
- Older cache formats miss once and are replaced after an eligible run. Missing or unreadable results, unresolved SDK layouts, malformed package maps, broken includes, and include cycles cause fresh analysis. A failed tool run or a change to the analyzed inputs while checks are running prevents publication.

Cache hits generate the standard report from saved findings. Tool-specific artifacts require a fresh execution. If you edit dependency sources outside the discovered source set or update an external tool outside the SDK checks, use a new output directory to force a fresh run.

### Cache stage timings

Cache-enabled text runs emit a start and completion record for each cache stage they reach, including changed-file runs at `--verbosity minimal`, full runs, and explicit cache builds. Completion records report elapsed seconds. A miss that publishes results can show these lines:

```text
Cache timing: initial-discovery done outcome=available elapsed=0.210s
Cache timing: initial-input-capture done outcome=available elapsed=4.520s
Cache timing: lookup done outcome=miss elapsed=0.018s
Cache timing: post-run-discovery done outcome=available elapsed=0.188s lookup=miss
Cache timing: post-run-input-capture done outcome=available elapsed=4.395s lookup=miss
Cache timing: sqlite-save done outcome=saved elapsed=0.074s lookup=miss
```

On a hit, the cache stages end with lookup and the saved findings are replayed:

```text
Cache timing: lookup done outcome=hit elapsed=0.062s
```

- Discovery measures the source walk and exclusion filtering. In changed-file runs, the Git queries precede discovery. The existing fresh-analysis selection summary measures matching the returned Git paths to candidates.
- Input capture reads the complete validity inputs, including discovered source contents and production analyzer code, plus the active baseline and applicable Flutter configuration and SDK inputs.
- Lookup measures the cache validity and scope checks and, on a hit, the SQLite snapshot read. Following fresh analysis, rediscovery and input recapture are measured separately before the finalized-baseline comparison.
- SQLite save starts with connection setup and ends after the write transaction commits and the connection closes. A stage that raises reports `failed`. A `publication skipped` record identifies failed tools, unavailable or changed inputs, or an exception during publication. The SQLite stage appears only when a write is attempted.

Single-file and JSON requests suppress these timings. Their existing stderr cache-hit marker remains visible. Tickets Watcher retains excerpts around the longest stdout waits, so a saved trace can contain only some records. The new measurements apply to future runs. The archived #22233 traces show wider gaps, so the time attributable to each cache stage in those runs remains unknown.

## Examples

### Multi-Language Analysis

Analyze multiple languages in a single run:

```bash
# Comma-separated
python main.py -l python,javascript -p ./src

# Space-separated
python main.py -l python javascript -p ./src

# Using aliases
python main.py -l py,ts -p ./src
```

### Quick Start

To get started quickly with the example project:

```bash
# 1. Activate the virtual environment
activate_environment.bat

# 2. Run the analyzer on the example directory
python main.py --language flutter --path example/lib --rules example/rules.json
```

### Test with the Example Directory

The project includes an `example/` directory with a sample Flutter project that exceeds the configured line limits.

> **Note:** All examples below assume you have already activated the virtual environment with `activate_environment.bat` (Windows) or `source venv/bin/activate` (Linux/Mac).

#### 1. Basic Analysis (Normal Output)
```bash
python main.py --language flutter --path example/lib --rules example/rules.json
```

**Output:**
```
ERRORS (1):
================================================================================
  sample_widget.dart
    File has 350 lines (limit: 300)

================================================================================
Summary: 1 error(s), 0 warning(s)
```

#### 2. Minimal Output Format
```bash
python main.py --language flutter --path example/lib --rules example/rules.json --verbosity minimal
```

**Output:**
```
sample_widget.dart errors:1 warnings:0 maxlines>350
Summary: 1 error(s), 0 warning(s)
```

#### 3. Verbose Output Format
```bash
python main.py --language flutter --path example/lib --rules example/rules.json --verbosity verbose
```

**Output:**
```
Analyzing 1 file(s)...

ERRORS (1):
================================================================================
  sample_widget.dart
    Rule: max_lines_per_file
    Severity: ERROR
    Lines: 350 / 300 (limit exceeded by 50)
    Message: File has 350 lines (limit: 300)

================================================================================
Files analyzed: 1
Files with violations: 1
Summary: 1 error(s), 0 warning(s)
```

#### 4. Show Only Errors
```bash
python main.py --language flutter --path example/lib --rules example/rules.json --loglevel error
```

**Output:**
```
ERRORS (1):
================================================================================
  sample_widget.dart
    File has 350 lines (limit: 300)

================================================================================
Summary: 1 error(s)
```

#### 5. Show Only Errors with Minimal Output
```bash
python main.py --language flutter --path example/lib --rules example/rules.json --verbosity minimal --loglevel error
```

**Output:**
```
sample_widget.dart errors:1 maxlines>350
Summary: 1 error(s)
```

#### 6. Save Reports to Files
```bash
python main.py --language flutter --path example/lib --rules example/rules.json --output reports/
```

**Output:**
```
Line count report saved to: reports/line_count_report.txt
```

This will create a `reports/` folder with analysis results in files instead of printing to console. Useful for CI/CD pipelines and automated reporting.

### Single File vs Directory Analysis

The `--path` argument is flexible and works with both directories and individual files:

#### Analyze a Single File

Perfect for checking a specific file during development:

```bash
# Analyze just the sample widget file
python main.py --language flutter --path example/lib/sample_widget.dart --rules example/rules.json
```

**When to use:**
- Quick check of a file you just modified
- Testing specific files in CI/CD
- Focused code review on changed files

#### Analyze a Directory

Recursively analyzes all `.dart` files in the directory and subdirectories:

```bash
# Analyze all files in the lib directory
python main.py --language flutter --path example/lib --rules example/rules.json
```

**When to use:**
- Full project analysis
- Pre-commit checks
- Comprehensive code quality audits

#### Single File Filtering

Use `--file` to show violations for one file. Most project-wide analyzers keep their existing whole-project behavior, while `dart_code_linter` scans the smallest parent folder covering the selected file under its configured `analyze_path` and reports metrics only for that file. A file directly under `lib` selects the whole `lib` tree.

```bash
# Run full project analysis but only show violations for home.dart
python main.py --language flutter --path ./lib --file ./lib/screens/home.dart --rules rules.json

# Override the default max 5 errors
python main.py --language flutter --path ./lib --file ./lib/screens/home.dart -m 10
```

**When to use:**
- Fast feedback loop while editing a single file
- AI-assisted development where you want to verify one file at a time
- When `--path` to a single file would miss project-wide analyzers (e.g., `dart analyze`)

#### Only Changed Files (git-aware)

Use `--only-changed` to report violations only for files that are new or modified vs git `HEAD` (includes untracked, skips deletes). `global_exclude_paths` and the `max_lines_per_file` excludes remove files from discovery. Each project's `exclude_paths` and `exclude_patterns` also remove files from that rule's scoped tool arguments. `dart_code_linter` runs against the smallest parent folders covering selected Dart files under `analyze_path`, then limits findings and exception-baseline updates to the exact selected files. When no selected Dart file is inside that directory, it does not run. The folder scan can still take time when a selected file's parent contains many unchanged files, especially when the file is directly under `lib`. Other filter-incapable analyzers remain skipped; see their analyzer documentation. Run a full check after broader analyzer configuration changes.

Set `CLI_ANALYZER_CHANGED_SINCE` to a commit to include tracked files changed between that commit and the working tree, along with current untracked files. This covers committed and uncommitted changes; deletions stay skipped and renames are reported by their new path. An unset or blank value keeps the usual `HEAD`-only behavior. An invalid value prints an error naming the variable and exits with code 1. The variable only affects `--only-changed`.

```bash
# Only the files dirty in git
python main.py --language flutter --path ./lib --only-changed --rules rules.json

# Include files changed since a commit (POSIX)
CLI_ANALYZER_CHANGED_SINCE=abc123 python main.py --language flutter --path ./lib --only-changed --rules rules.json

# Pair with --output for cache fast-path on repeat runs
python main.py --language flutter --path ./lib --only-changed --output ./reports
```

On Windows Command Prompt, set the variable before running the command:

```bat
set CLI_ANALYZER_CHANGED_SINCE=abc123
python main.py --language flutter --path .\lib --only-changed --rules rules.json
```

**When to use:**
- Iterating on a feature branch — see only what you're touching
- Pre-commit / pre-push checks on the working tree
- Quickly re-checking after edits without scrolling past unrelated violations

#### Running a Single Analyzer

Use `--only-analyzer` to run just one (or a few) analyzer(s) from your `--rules` file for this run, without editing `rules.json`. Every other enabled rule is skipped; the violation cache is disabled since the result would only be a partial run.

```bash
# Only check line counts, ignore ruff/pmd/dart_analyze/etc. even though they're enabled in rules.json
python main.py --language flutter --path ./lib --rules rules.json --only-analyzer max_lines_per_file

# Multiple analyzers (space- or comma-separated)
python main.py --language python --path ./src --only-analyzer max_lines_per_file,ruff_analyze
```

Analyzer names match the keys in `rules.json` — see `--list-analyzers` to look them up. An unrecognized name logs a warning and contributes no violations. Mutually exclusive with `--build-cache`.

**When to use:**
- Fast-checking one rule (e.g. line count) without the full analyzer suite
- Debugging why a specific analyzer flags (or doesn't flag) a violation
- Skipping slow analyzers (PMD, dart analyze) when you only care about one thing right now

### Analyze Your Own Flutter Project

```bash
# Analyze entire Flutter project
python main.py --language flutter --path /path/to/your/flutter/project/lib

# Analyze specific directory
python main.py --language flutter --path /path/to/your/flutter/project/lib/widgets

# Analyze single file
python main.py --language flutter --path /path/to/your/flutter/project/lib/main.dart
```

### Analyzing This Repository

The full analysis of this repository (`tools\analyze_code.bat`) uses `code_analysis_rules.json`. It skips ticket archives (`tickets/`), temporary work (`tmp/`) and virtual environments (`venv/`, `.venv/`), including nested copies.

Git ignore rules and analyzer exclusions are separate: do not rely on `.gitignore` to keep a folder out of the analysis. Each enabled analyzer has its own `exclude_patterns`, so add a new folder to all of them. `semgrep_analyze` lists plain folder names (`tmp`) here; path globs (`**/tmp/**`) work too, see [semgrep_analyze](docs/analyzers/semgrep_analyze.md#exclude-patterns).

## Configuration

### Rules Configuration File

The rules are defined in a JSON file (default: `rules.json`):

```json
{
  "max_lines_per_file": {
    "enabled": true,
    "warning": 300,
    "error": 500
  }
}
```

**Configuration Options:**

- `enabled`: Boolean to enable/disable the rule
- `warning`: Line count threshold for warnings
- `error`: Line count threshold for errors

### Creating Custom Rules Files

You can create multiple rule files for different scenarios:

```bash
# Strict rules for production code
python main.py --language flutter --path lib/ --rules rules-strict.json

# Lenient rules for test code
python main.py --language flutter --path test/ --rules rules-lenient.json
```

**Example `rules-strict.json`:**
```json
{
  "max_lines_per_file": {
    "enabled": true,
    "warning": 200,
    "error": 300
  }
}
```

**Example `rules-lenient.json`:**
```json
{
  "max_lines_per_file": {
    "enabled": true,
    "warning": 500,
    "error": 1000
  }
}
```

### Log Level Configuration

The analyzer supports flexible log level configuration at three levels: global, per-rule, and via CLI flag.

#### Log Level Hierarchy

Log levels are resolved using the following precedence (highest to lowest):

1. **CLI flag `--loglevel`** (highest priority, overrides everything)
2. **Per-rule `log_level`** in rules.json
3. **Global `log_level`** in rules.json
4. **Default: "all"** (if nothing is specified)

#### Available Log Levels

- `all`: Show all violations (INFO, WARNING, ERROR)
- `warning`: Show only WARNING and ERROR violations
- `error`: Show only ERROR violations

#### Global Log Level

Set a default log level for all rules at the top level of `rules.json`:

```json
{
  "log_level": "warning",
  "max_lines_per_file": {
    "enabled": true,
    "warning": 300,
    "error": 500
  },
  "dart_analyze": {
    "enabled": true
  }
}
```

This will filter all rules to show only warnings and errors by default.

#### Per-Rule Log Level

Override the log level for specific rules:

```json
{
  "log_level": "all",
  "max_lines_per_file": {
    "enabled": true,
    "log_level": "error",
    "warning": 300,
    "error": 500
  },
  "dart_analyze": {
    "enabled": true,
    "log_level": "warning"
  },
  "pmd_duplicates": {
    "enabled": true,
    "minimum_tokens": 100
  }
}
```

In this example:
- `max_lines_per_file` only shows ERROR violations
- `dart_analyze` shows WARNING and ERROR violations
- `pmd_duplicates` inherits the global "all" level

#### CLI Flag Override

The `--loglevel` CLI flag overrides all configuration:

```bash
# Ignores all rules.json log_level settings, shows only errors
python main.py --language flutter --path lib/ --loglevel error

# Uses rules.json log_level settings (no CLI override)
python main.py --language flutter --path lib/
```

#### Example Use Cases

**Use Case 1: Strict CI/CD Pipeline**
```json
{
  "log_level": "error",
  "max_lines_per_file": {
    "enabled": true,
    "warning": 300,
    "error": 500
  },
  "dart_analyze": {
    "enabled": true
  }
}
```

CI/CD will only fail on errors, warnings are ignored (unless `--fail-on-warnings` is passed).

**Use Case 2: Focus on Specific Rules**
```json
{
  "log_level": "all",
  "max_lines_per_file": {
    "enabled": true,
    "log_level": "error",
    "warning": 300,
    "error": 500
  },
  "dart_analyze": {
    "enabled": true,
    "log_level": "warning"
  }
}
```

- See all issues from most rules
- Only see critical file length violations
- Hide info-level issues from dart analyze

**Use Case 3: Development vs Production**

**rules-dev.json** (show everything):
```json
{
  "log_level": "all",
  "dart_analyze": {
    "enabled": true
  }
}
```

**rules-production.json** (strict):
```json
{
  "log_level": "error",
  "dart_analyze": {
    "enabled": true
  }
}
```

```bash
# Development: see all issues
python main.py --language flutter --path lib/ --rules rules-dev.json

# CI/CD: fail only on errors
python main.py --language flutter --path lib/ --rules rules-production.json
```

### PMD Duplicate Code Detection

The analyzer integrates with [PMD](https://pmd.github.io/)'s Copy-Paste Detector (CPD) to find duplicate code blocks across your project.

#### Enabling PMD Duplicate Detection

1. Install [PMD](https://pmd.github.io/) (see Installation step 4)
2. Enable the rule in `rules.json`:

```json
{
  "max_lines_per_file": {
    "enabled": true,
    "warning": 300,
    "error": 500
  },
  "pmd_duplicates": {
    "enabled": true,
    "minimum_tokens": 100,
    "max_results": 50,
    "exclude_patterns": {
      "dart": ["*.g.dart", "*.freezed.dart"],
      "python": ["**/__pycache__/**", "*.pyc"],
      "java": ["**/target/**", "**/build/**"],
      "javascript": ["**/node_modules/**", "**/dist/**", "**/build/**"],
      "typescript": ["**/node_modules/**", "**/dist/**", "**/build/**"]
    }
  }
}
```

**Configuration Options:**

- `enabled`: Enable/disable duplicate code detection
- `minimum_tokens`: Minimum number of duplicate tokens to report (lower = more sensitive)

- `max_results`:
Maximum number of duplicate blocks to report (keeps largest duplicates when exceeded)
Limit the maximum amount of errors this way.

- `exclude_patterns`: Language-specific glob patterns to exclude (e.g., `*.g.dart` for generated files, `**/node_modules/**` for dependencies)

#### Using PMD Duplicate Detection

**Console Output (Text Format):**
```bash
python main.py --language flutter --path lib/
```

The duplicate code report will be printed directly to the console.

**File Output (CSV Format):**
```bash
python main.py --language flutter --path lib/ --output reports/
```

This creates two files:
- `reports/line_count_report.txt` - Line count analysis
- `reports/duplicate_code.csv` - Duplicate code detection results

#### First-Time Setup

On first run with PMD enabled, you'll be prompted to enter the path to PMD:

```
PMD path not configured. Please enter the path to pmd.bat
[Default: E:\downloads\pmd-dist-7.17.0-bin\pmd-bin-7.17.0\bin\pmd.bat]:
```

Enter the path to your PMD installation, or press Enter to use the default. The path will be saved to `settings.ini` for future use.

#### Supported Languages for Duplicate Detection

- Dart/Flutter
- Python
- Java
- JavaScript
- TypeScript

#### Example: Finding Duplicates in a Flutter Project

```bash
# Enable pmd_duplicates in rules.json first
python main.py --language flutter --path lib/ --output reports/
```

**Output:**
```
Duplicate code report saved to: reports/duplicate_code.csv
Line count report saved to: reports/line_count_report.txt
```

The CSV file contains:
- Number of duplicate lines
- Number of duplicate tokens
- Number of occurrences
- File locations of duplicates

### Dart Static Analysis

The analyzer integrates with Flutter/Dart's built-in `dart analyze` tool to perform comprehensive static analysis on Dart/Flutter projects. This catches issues like unused variables, type errors, missing return types, and many other code quality issues.

#### Enabling Dart Analysis

1. Install Flutter/Dart SDK (see Installation step 5)
2. Ensure the rule is enabled in `rules.json`:

```json
{
  "max_lines_per_file": {
    "enabled": true,
    "warning": 300,
    "error": 500
  },
  "pmd_duplicates": {
    "enabled": true,
    "minimum_tokens": 100
  },
  "dart_analyze": {
    "enabled": true
  }
}
```

**Note:** The `dart_analyze` rule is enabled by default for Flutter/Dart projects.

#### Using Dart Analysis

**Console Output:**
```bash
python main.py --language flutter --path lib/
```

Dart analyze will run automatically on Flutter/Dart projects and report issues with their original severity levels (info, warning, error).

**File Output:**
```bash
python main.py --language flutter --path lib/ --output reports/
```

This creates `reports/dart_analyze.csv` with the full analysis results in CSV format.

#### First-Time Setup

If `dart` is not found in your PATH, you'll be prompted:

```
Dart executable not found in PATH.
Please ensure Flutter/Dart SDK is installed.
Download from: https://docs.flutter.dev/get-started/install

Enter path to dart executable (or press Enter to skip):
```

Enter the path to your Dart executable (e.g., `C:\flutter\bin\dart.exe`), or press Enter to skip. The path will be saved to `settings.ini` for future use.

#### What Dart Analyze Detects

The `dart analyze --fatal-infos` command checks for:

- **Errors**: Type errors, undefined methods, syntax errors
- **Warnings**: Missing return types, unused imports, deprecated API usage
- **Infos**: Unused variables, unnecessary casts, style guide violations
- **Lints**: Code style and best practice recommendations

#### Severity Mapping

The analyzer preserves Dart's original severity levels:
- `info` → INFO (informational issues)
- `warning` → WARNING (code smells, potential issues)
- `error` → ERROR (code that won't compile or will fail at runtime)

#### Example: Analyzing a Flutter Project

```bash
# Analyze with all rules including dart analyze
python main.py --language flutter --path lib/

# Only show errors from dart analyze
python main.py --language flutter --path lib/ --loglevel error

# Save dart analyze results to file
python main.py --language flutter --path lib/ --output reports/
```

**Example Output:**
```
Dart analyze found 3 issue(s)

ERRORS (1):
================================================================================
  lib/main.dart
    The method 'foo' isn't defined for the type 'String' (undefined_method) at line 23, column 5

WARNINGS (1):
================================================================================
  lib/utils.dart
    Missing return type (type_annotate_public_apis) at line 15, column 3

INFO (1):
================================================================================
  lib/widgets/button.dart
    The declaration 'unusedVar' isn't referenced (unused_element) at line 10, column 7
```

#### Generated Files Handling

Generated Dart files (like `*.g.dart`, `*.freezed.dart`) are automatically handled by Dart's analyzer. These files typically include `// ignore_for_file` comments at the top, which suppress lint warnings while still reporting errors. **No additional configuration is needed.**

### Flutter Analyze

The analyzer integrates with Flutter's built-in `flutter analyze` tool to perform comprehensive static analysis specifically for Flutter projects. This is similar to `dart analyze` but uses the Flutter executable and is particularly useful for Flutter-specific validations.

#### Enabling Flutter Analyze

1. Install Flutter SDK (see Installation step 5)
2. Enable the rule in `rules.json`:

```json
{
  "dart_analyze": {
    "enabled": true
  },
  "flutter_analyze": {
    "enabled": true,
    "exclude_patterns": ["*.g.dart", "*.freezed.dart"]
  }
}
```

**Configuration Options:**

- `enabled`: Enable/disable flutter analyze analysis
- `exclude_patterns`: Glob patterns for files to exclude (for future use)

**Note:** The `flutter_analyze` rule is disabled by default. Enable it if you want to use `flutter` executable instead of `dart` for analysis.

#### Flutter Project Detection

The analyzer automatically detects Flutter projects by checking `pubspec.yaml` for a `flutter:` dependency. If detected, it will run `flutter analyze` on the project root.

#### Using Flutter Analyze

**Console Output:**
```bash
python main.py --language flutter --path lib/
```

Flutter analyze will run automatically on detected Flutter projects and report issues with their original severity levels (info, warning, error).

**File Output:**
```bash
python main.py --language flutter --path lib/ --output reports/
```

This creates `reports/flutter_analyze.csv` with the full analysis results in CSV format.

#### First-Time Setup

If `flutter` is not found in your PATH, you'll be prompted:

```
Flutter executable not found in PATH.
Please ensure Flutter SDK is installed.
Download from: https://docs.flutter.dev/get-started/install

Enter path to flutter executable (or press Enter to skip):
```

Enter the path to your Flutter executable (e.g., `C:\flutter\bin\flutter.bat`), or press Enter to skip. The path will be saved to `settings.ini` for future use.

#### What Flutter Analyze Detects

The `flutter analyze` command checks for:

- **Errors**: Type errors, undefined methods, syntax errors
- **Warnings**: Missing return types, unused imports, deprecated API usage, implementation imports
- **Infos**: Unused variables, unnecessary imports, style guide violations

#### Severity Mapping

The analyzer maps Flutter analyze severity levels:
- `info` → INFO (informational issues like unnecessary imports)
- `warning` → WARNING (code smells, unused code)
- `error` → ERROR (code that won't compile or will fail at runtime)

#### Example Output

**Console:**
```
Flutter analyze found 5 issue(s)

WARNINGS (4):
================================================================================
  lib/screens/directory_browser_screen.dart
    Unused import: 'package:path/path.dart' (unused_import) at line 3, column 8

  lib/screens/directory_browser_screen.dart
    Unused import: 'package:saf/src/storage_access_framework/api.dart' (unused_import) at line 6, column 8

  lib/screens/directory_browser_screen.dart
    Unused import: '../models/sort_settings.dart' (unused_import) at line 7, column 8

  lib/screens/directory_browser_screen.dart
    Unused import: '../utils/custom_snackbar_helper.dart' (unused_import) at line 12, column 8

INFO (1):
================================================================================
  lib/screens/directory_browser_screen.dart
    Import of a library in the 'lib/src' directory of another package (implementation_imports) at line 6, column 8
```

**CSV Format (`flutter_analyze.csv`):**
```csv
file,line,column,severity,code,message
lib/screens/directory_browser_screen.dart,3,8,WARNING,unused_import,Unused import: 'package:path/path.dart'
lib/screens/directory_browser_screen.dart,6,8,WARNING,unused_import,Unused import: 'package:saf/src/storage_access_framework/api.dart'
lib/screens/directory_browser_screen.dart,6,8,INFO,implementation_imports,Import of a library in the 'lib/src' directory of another package
```

#### Flutter vs Dart Analyze

Both `dart_analyze` and `flutter_analyze` provide similar functionality. Choose based on your needs:

- **Use `dart_analyze`**: For general Dart projects, or when you want JSON output format
- **Use `flutter_analyze`**: For Flutter projects, or when you prefer using the Flutter executable
- **Use both**: Can be enabled simultaneously (though usually redundant)

#### Integration with Other Rules

Flutter analyze works alongside other analyzer rules:

```bash
# All rules enabled
python main.py --language flutter --path lib/ --output reports/

# This can create:
# - reports/line_count_report.csv
# - reports/duplicate_code.csv
# - reports/dart_analyze.csv (if enabled)
# - reports/flutter_analyze.csv (if enabled)
# - reports/dart_code_linter.csv (if enabled)
```

### Dart Code Linter - Code Metrics Analysis

The analyzer integrates with [dart_code_linter](https://pub.dev/packages/dart_code_linter) to perform advanced code metrics analysis on Dart/Flutter projects. This provides detailed metrics like cyclomatic complexity, maintainability index, lines of code per function/class, and more.

#### Enabling Dart Code Linter

1. The rule is disabled by default in `rules.json`. Enable it by setting `"enabled": true`:

```json
{
  "dart_code_linter": {
    "enabled": true,
    "auto_install": false,
    "analyze_path": "lib",
    "metrics": {
      "cyclomatic-complexity": {
        "warning": 10,
        "error": 20
      },
      "lines-of-code": {
        "warning": 50,
        "error": 100
      },
      "number-of-methods": {
        "warning": 10,
        "error": 20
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
      }
    }
  }
}
```

**Configuration Options:**

- `enabled`: Enable/disable dart_code_linter analysis
- `auto_install`: If `true`, automatically runs `dart pub add --dev dart_code_linter` if not installed
- `analyze_path`: Path to analyze (default: `lib`)
- `metrics`: Metric thresholds for warning and error levels

#### Installing dart_code_linter

**Option 1: Manual Installation (Recommended)**
```bash
cd your-flutter-project
dart pub add --dev dart_code_linter
```

**Option 2: Automatic Installation**

Set `"auto_install": true` in `rules.json`, and the analyzer will install it automatically if not found in `pubspec.yaml`.

#### Using Dart Code Linter

**Console Output:**
```bash
python main.py --language flutter --path lib/
```

Dart Code Linter will analyze your code and report metric violations based on configured thresholds.

**File Output:**
```bash
python main.py --language flutter --path lib/ --output reports/
```

This creates `reports/dart_code_linter.csv` with all metric violations.

#### Supported Metrics

The following metrics can be configured with warning and error thresholds:

| Metric ID | Description | Normal Direction |
|-----------|-------------|------------------|
| `cyclomatic-complexity` | Number of linearly independent paths through code | Higher is worse |
| `lines-of-code` | Number of lines in a function/method | Higher is worse |
| `source-lines-of-code` | Non-comment, non-blank lines of code | Higher is worse |
| `number-of-methods` | Number of methods in a class | Higher is worse |
| `technical-debt` | Estimated hours of technical debt | Higher is worse |
| `maintainability-index` | Maintainability score (0-100) | **Lower is worse** |
| `maximum-nesting-level` | Maximum depth of nested blocks | Higher is worse |
| `halstead-volume` | Halstead complexity volume metric | Higher is worse |
| `weight-of-class` | Class weight metric | Higher is worse |

**Note:** For `maintainability-index`, lower values indicate worse code. A value of 100 is perfect, while lower scores indicate harder-to-maintain code.

#### Example Output

**Console:**
```
Dart Code Linter found 5 metric violation(s)

ERRORS (2):
================================================================================
  lib/services/data_processor.dart
    cyclomatic-complexity = 25 >= 20 (threshold) in function processData

  lib/widgets/complex_form.dart
    lines-of-code = 120 >= 100 (threshold) in class ComplexForm

WARNINGS (3):
================================================================================
  lib/utils/helper.dart
    cyclomatic-complexity = 12 >= 10 (threshold) in function calculateResult

  lib/models/user.dart
    number-of-methods = 15 >= 10 (threshold) in class User

  lib/widgets/dashboard.dart
    maintainability-index = 35 <= 40 (threshold) in function buildDashboard
```

**CSV Format (`dart_code_linter.csv`):**
```csv
file_path,metric,severity,message
lib/services/data_processor.dart,dart_code_linter,ERROR,"cyclomatic-complexity = 25 >= 20 (threshold) in function processData"
lib/widgets/complex_form.dart,dart_code_linter,ERROR,"lines-of-code = 120 >= 100 (threshold) in class ComplexForm"
```

#### Customizing Metric Thresholds

Adjust thresholds in `rules.json` based on your project's needs:

**Strict Configuration (for new/clean code):**
```json
{
  "dart_code_linter": {
    "enabled": true,
    "metrics": {
      "cyclomatic-complexity": {
        "warning": 5,
        "error": 10
      },
      "lines-of-code": {
        "warning": 30,
        "error": 50
      },
      "maintainability-index": {
        "warning": 60,
        "error": 40
      }
    }
  }
}
```

**Lenient Configuration (for legacy code):**
```json
{
  "dart_code_linter": {
    "enabled": true,
    "metrics": {
      "cyclomatic-complexity": {
        "warning": 20,
        "error": 30
      },
      "lines-of-code": {
        "warning": 100,
        "error": 200
      },
      "maintainability-index": {
        "warning": 30,
        "error": 10
      }
    }
  }
}
```

#### Focusing on Specific Metrics

You can track only the metrics you care about by removing others from the configuration:

```json
{
  "dart_code_linter": {
    "enabled": true,
    "metrics": {
      "cyclomatic-complexity": {
        "warning": 10,
        "error": 20
      },
      "maintainability-index": {
        "warning": 40,
        "error": 20
      }
    }
  }
}
```

Only metrics listed in the configuration will be checked. Unlisted metrics will be ignored.

#### Integration with Other Rules

Dart Code Linter works alongside other analyzer rules:

```bash
# All rules enabled (line count + duplicates + dart analyze + dart_code_linter)
python main.py --language flutter --path lib/ --output reports/

# This creates:
# - reports/line_count_report.csv
# - reports/duplicate_code.csv
# - reports/dart_analyze.csv
# - reports/dart_code_linter.csv
```

### Python Auto-Fix with Ruff

The analyzer includes a dedicated tool to automatically fix Python code issues using Ruff. It uses the same configuration from your `rules.json` file.

#### Using the Ruff Fixer

**Quick Start (Windows):**
```bash
fix_python_ruff_issues.bat
```

**Manual Usage:**
```bash
python ruff_fixer.py --path . --rules code_analysis_rules.json
```

**Dry Run (show what would be fixed):**
```bash
python ruff_fixer.py --path . --rules code_analysis_rules.json --dry-run
```

#### Ruff Fixer Options

| Option | Description | Default |
|--------|-------------|---------|
| `--path` | Path to code directory or file | Required |
| `--rules` | Path to rules JSON file | `code_analysis_rules.json` |
| `--dry-run` | Show changes without applying | False |

The fixer reads the `ruff_analyze` configuration from your rules JSON:
- `select`: Which rule categories to check/fix
- `ignore`: Rules to ignore
- `exclude_patterns`: Directories to skip

#### Example Workflow

```bash
# 1. First, analyze to see issues
python main.py --language python --path . --rules code_analysis_rules.json

# 2. Auto-fix the issues
python ruff_fixer.py --path . --rules code_analysis_rules.json

# 3. Re-analyze to confirm fixes
python main.py --language python --path . --rules code_analysis_rules.json
```

### ESLint Analysis (JavaScript/TypeScript/Svelte)

The analyzer integrates with [ESLint](https://eslint.org/) for JavaScript and TypeScript linting. It auto-detects Svelte projects and conditionally includes `.svelte` files.

#### Enabling ESLint Analysis

Enable the rule in `rules.json`:

```json
{
  "eslint_analyze": {
    "enabled": true,
    "config_mode": "auto",
    "exclude_patterns": ["node_modules/**", "dist/**", "build/**", "coverage/**"]
  }
}
```

**Configuration Options:**

- `enabled`: Enable/disable ESLint analysis
- `config_mode`: How to resolve ESLint config — `"auto"` (detect project config), `"project"` (require project config), or `"builtin"` (use rules from `rules.json` only)
- `exclude_patterns`: Glob patterns for files/directories to exclude
- `extensions`: Explicitly set file extensions to lint (e.g., `[".js", ".ts", ".svelte"]`). If omitted, extensions are auto-detected

#### Svelte Support

The analyzer auto-detects Svelte projects. The behavior depends on whether `eslint-plugin-svelte` is installed in the target project:

| Condition | Behavior |
|---|---|
| Plugin installed (`node_modules/eslint-plugin-svelte` exists) | `.svelte` files are automatically included for ESLint |
| Plugin not installed, `.svelte` files exist | Warning printed, `.svelte` files skipped |
| No `.svelte` files in project | Standard JS/TS extensions only |

**Important:** Installing `eslint-plugin-svelte` alone is not enough. The target project's ESLint config must also be set up to use the Svelte parser. Without this, ESLint will try to parse `.svelte` files as plain JavaScript, resulting in `Parsing error: Unexpected token <` on every `.svelte` file.

#### Setting Up ESLint for Svelte Projects

1. Install the plugin and parser in your project:

```bash
npm install --save-dev eslint-plugin-svelte svelte-eslint-parser
```

2. Add a Svelte config block to your `eslint.config.js` (ESLint 9 flat config):

```javascript
import sveltePlugin from 'eslint-plugin-svelte';
import svelteParser from 'svelte-eslint-parser';
import tsparser from '@typescript-eslint/parser';

export default [
    // ... your existing JS/TS config ...
    {
        files: ['**/*.svelte'],
        languageOptions: {
            parser: svelteParser,
            parserOptions: {
                parser: tsparser,  // for TypeScript in <script lang="ts">
                ecmaVersion: 'latest',
                sourceType: 'module'
            }
        },
        plugins: {
            svelte: sveltePlugin
        },
        rules: {
            ...sveltePlugin.configs.recommended.rules
        }
    },
    // ... ignores, etc. ...
];
```

Without this configuration, the analyzer will correctly detect the plugin and include `.svelte` files, but ESLint will fail to parse them.

#### Using ESLint Analysis

**Console Output:**
```bash
python main.py --language javascript --path src/
```

**File Output:**
```bash
python main.py --language javascript --path src/ --output reports/
```

This creates `reports/eslint_analyze.csv` with all ESLint violations.

### Svelte Check (Svelte/TypeScript Type Checking)

The analyzer integrates with [svelte-check](https://github.com/sveltejs/language-tools/tree/master/packages/svelte-check) for type checking Svelte and TypeScript code in SvelteKit projects.

#### Enabling Svelte Check

Enable the rule in your project's rules JSON file (passed via `--rules`, default: `rules.json`):

```json
{
  "svelte_check": {
    "enabled": true,
    "tsconfig": "./tsconfig.json"
  }
}
```

**Configuration Options:**

- `enabled`: Enable/disable svelte-check analysis
- `tsconfig`: Path to `tsconfig.json` (default: `./tsconfig.json`)
- `compiler_warnings`: Map of Svelte compiler warning codes to their level. Each key is a warning code, each value is `"ignore"` or `"error"`. Passed as the `--compiler-warnings` flag to svelte-check

#### Suppressing Compiler Warnings

Use the `compiler_warnings` option to suppress known false positives. For example, SvelteKit passes `params` to every page component, which triggers `unused-export-let` warnings on every route file. To suppress these:

```json
{
  "svelte_check": {
    "enabled": true,
    "tsconfig": "./tsconfig.json",
    "compiler_warnings": {
      "unused-export-let": "ignore"
    }
  }
}
```

This passes `--compiler-warnings unused-export-let:ignore` to svelte-check. Multiple warnings can be suppressed by adding more entries to the map.

#### Using Svelte Check

**Console Output:**
```bash
python main.py --language javascript --path src/
```

**File Output:**
```bash
python main.py --language javascript --path src/ --output reports/
```

This creates `reports/svelte_check.csv` with all svelte-check violations.

#### First-Time Setup

If `svelte-check` is not found, you'll be prompted to enter the path to the executable (e.g., `node_modules/.bin/svelte-check`). The path will be saved to `settings.ini` for future use.

### TypeScript Type Checking (tsc)

The analyzer integrates with TypeScript's `tsc --noEmit` for project-wide type checking.

#### Enabling TypeScript Type Checking

Enable the rule in `rules.json`:

```json
{
  "tsc_analyze": {
    "enabled": true,
    "tsconfig": "./tsconfig.json",
    "skip_svelte_resolve_errors": true,
    "ignore_codes": ["TS2614"]
  }
}
```

**Configuration Options:**

- `enabled`: Enable/disable tsc type checking
- `tsconfig`: Path to `tsconfig.json` (default: `./tsconfig.json`)
- `skip_svelte_resolve_errors`: Filter out `TS2614` errors referencing `*.svelte` files (common false positives in Svelte projects)
- `ignore_codes`: List of TypeScript error codes to ignore (e.g., `["TS2614", "TS6133"]`)

#### Using TypeScript Type Checking

**Console Output:**
```bash
python main.py --language javascript --path src/
```

**File Output:**
```bash
python main.py --language javascript --path src/ --output reports/
```

This creates `reports/tsc_analyze.csv` with all TypeScript violations.

#### First-Time Setup

If `tsc` is not found in your PATH, you'll be prompted to enter the path to the executable (e.g., `node_modules/.bin/tsc`). The path will be saved to `settings.ini` for future use.

### AutoHotkey Validation (v1 & v2)

The analyzer validates AutoHotkey scripts by running the **real AHK interpreter**
in load-but-don't-execute mode and parsing its syntax/load errors. No standalone
AHK linter is required. Both AutoHotkey v1 and v2 are supported, chosen per script
(a `#Requires AutoHotkey v2` line selects v2, otherwise v1).

AutoHotkey projects are `#Include`-based, so only **root** scripts (entry points
not included by any other file) are validated; validating a root pulls in its whole
include tree and errors map back to the correct sub-file. Scripts are never executed
(no GUI / app launch).

#### Enabling AutoHotkey Validation

```json
{
  "autohotkey_analyze": {
    "enabled": true
  }
}
```

#### Using AutoHotkey Validation

```bash
python main.py --language autohotkey --path ./src
python main.py --language ahk --path ./src --output reports/
```

This creates `reports/autohotkey_analyze.csv` with any syntax/load errors.

#### First-Time Setup

AutoHotkey is not on PATH by default, so on first run you are prompted for the
interpreter path(s), saved to `settings.ini`:

```ini
[autohotkey]
autohotkey_v2_path = C:\Program Files\AutoHotkey\v2\AutoHotkey64.exe
autohotkey_v1_path = C:\Program Files\AutoHotkey\AutoHotkeyU64.exe
```

Only the version(s) your scripts use are required. If a needed interpreter is not
configured, validation for those scripts is skipped (not a failure). See
[docs/analyzers/autohotkey_analyze.md](docs/analyzers/autohotkey_analyze.md) and
[docs/setup/AUTOHOTKEY.md](docs/setup/AUTOHOTKEY.md) for details. For Arduino/C++, see
[docs/setup/ARDUINO_CPP.md](docs/setup/ARDUINO_CPP.md).

## Project Structure

```
cli-code-analyzer/
├── main.py                 # CLI entry point
├── cli_parser.py           # Argument parsing
├── cli_analysis.py         # Runs an analysis from parsed arguments
├── analyzer.py             # Orchestration (project-wide and per-file rules)
├── analyzer_registry.py    # Languages -> available analyzers
├── file_discovery.py       # File discovery and language extensions
├── git_changes.py          # --only-changed file selection
├── violation_cache.py      # SQLite violation cache
├── reporter.py             # Text/JSON/CSV output
├── config.py / settings.py # rules.json loading / settings.ini tool paths
├── ruff_fixer.py, php_fixer.py, dart_fixer.py  # Auto-fix tools
├── rules/                  # One module per analyzer (BaseRule subclasses)
├── dependency_audit/       # --audit-dependencies
├── function_complexity/    # --most-complex-function
├── semgrep_rules/          # Bundled Semgrep rules
├── docs/
│   ├── RULES_JSON.md       # rules.json reference
│   ├── analyzers/          # Per-analyzer docs
│   └── setup/              # Per-language setup guides
├── tests/                  # pytest suite
├── example/                # Example projects and rules for testing
└── rules.json              # Default rules configuration
```

## Exit Codes

- By default, `0` means no errors were found and `1` means an error or execution failure occurred. Warnings and informational findings do not fail the run.
- Set the global `fail_on` key in `rules.json` to `"warning"` to fail on warnings and errors, or `"all"` to fail on findings of any severity. Only findings included after log-level filtering count; execution failures always return `1`. See [Fail on in the rules reference](docs/RULES_JSON.md#fail-on).
- With `--fail-on-warnings`, a reported WARNING also exits `1`; INFO never does. `--loglevel error` hides warnings, so they do not fail the run either.
- Example: `python main.py --language python --path ./src --only-changed --fail-on-warnings`

`--fail-on-findings` overrides `fail_on` and returns `1` for any reported finding, including informational findings, or for an execution failure. `--loglevel` decides which findings are reported.

## Use Cases

### CI/CD Integration

Add to your CI/CD pipeline to enforce code quality:

```bash
# GitHub Actions, GitLab CI, etc.
python main.py --language flutter --path lib/ --loglevel error --verbosity minimal
```

This will fail the build if any files exceed the error threshold.

**With File Output for Artifact Storage:**

```bash
# Save reports as CI artifacts
python main.py --language flutter --path lib/ --output ci-reports/
```

The generated reports can be stored as CI artifacts for later review.

### Pre-commit Hook

Create a pre-commit hook to check code before commits:

```bash
#!/bin/bash
python main.py --language flutter --path lib/ --verbosity minimal
```

### Post-Implementation Workflow (Claude Code)

For AI-assisted development with [Claude Code](https://claude.com/claude-code), automate analysis after every feature, plan, or bugfix using `--only-changed` plus a project-local bat file.

**1. Project layout:**

```
your-project/
├── code_analysis_rules.json
├── tools/
│   ├── analyze_code_config.bat           # shared config (CLI_ANALYZER_PATH, LANGUAGE)
│   └── analyze_changed_and_new_files.bat # runs analyzer with --only-changed
└── CLAUDE.md                             # mandates running the bat after each change
```

**2. `tools/analyze_code_config.bat`:**

```batch
@echo off
set CLI_ANALYZER_PATH=D:\GIT\BenjaminKobjolke\cli-code-analyzer
set LANGUAGE=flutter
```

**3. `tools/analyze_changed_and_new_files.bat`:**

```batch
@echo off
if not exist "%~dp0analyze_code_config.bat" (
    echo ERROR: analyze_code_config.bat not found.
    exit /b 1
)
call "%~dp0analyze_code_config.bat"
cd /d "%~dp0.."

"%CLI_ANALYZER_PATH%\venv\Scripts\python.exe" "%CLI_ANALYZER_PATH%\main.py" --language %LANGUAGE% --path "." --only-changed --verbosity minimal --output "code_analysis_results" --rules "code_analysis_rules.json"

cd /d "%~dp0"
```

**4. CLAUDE.md section telling the agent to run the bat after every feature / finished plan / bugfix.**

The `/analyze:enforce-post-feature-workflow` Claude Code skill (in `BenjaminKobjolke/claude-code/commands/analyze/`) audits a project and installs all three pieces automatically.

### Code Review

Use during code reviews to identify files that need refactoring:

```bash
python main.py --language flutter --path lib/ --verbosity verbose
```

### Duplicate Code Refactoring

Find and eliminate duplicate code across your project:

```bash
# Generate duplicate code report
python main.py --language flutter --path lib/ --output reports/

# Review the reports/duplicate_code.csv file
# Refactor duplicated code into reusable functions/classes
```

## Extending the Analyzer

See [CREATING_NEW_ANALYZER.md](CREATING_NEW_ANALYZER.md) for the step-by-step guide: create a `BaseRule` subclass in `rules/`, export it from `rules/__init__.py`, register it in `analyzer.py` and `analyzer_registry.py`, add its default config to `rules.json`, and document it in `docs/analyzers/`. New file extensions go in `FileDiscovery.LANGUAGE_EXTENSIONS` in `file_discovery.py`.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Support

For issues, questions, or contributions, please visit the [GitHub repository](https://github.com/BenjaminKobjolke/cli-code-analyzer).
