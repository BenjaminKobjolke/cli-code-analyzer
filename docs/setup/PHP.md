# PHP Project Setup

This guide explains how to set up cli-code-analyzer for PHP projects.

## Prerequisites

- Python 3.9+
- PHP 8.4+
- Composer
- PMD (optional, for duplicate code detection)
- Composer dependencies from the analyzer checkout (includes PHPMD 3 for function-level
  complexity and design checks)
- Lizard (bundled Python dependency, function-level metrics)
- Semgrep (optional, pattern scanning: `pip install semgrep`) — see [semgrep_analyze](../analyzers/semgrep_analyze.md)

## Quick Start

1. Install PHP dependencies:
   ```bash
   cd php
   install.bat
   # or: composer install
   ```

2. Run analysis (the Composer setup installs the bundled PHPMD executable):
   ```bash
   python main.py --language php --path /path/to/your/project
   ```

## Available Rules

| Rule | Description |
|------|-------------|
| `max_lines_per_file` | Checks file length against warning/error thresholds |
| `pmd_duplicates` | Detects duplicate code blocks (requires PMD) |
| `pmd_similar_code` | Detects structurally similar code patterns (requires PMD) |
| `phpstan_analyze` | Static analysis using PHPStan |
| `php_cs_fixer` | Code style checking using PHP-CS-Fixer |
| `intelephense_analyze` | LSP-based diagnostics using Intelephense |
| `phpmd_analyze` | PHPMD function complexity, path complexity, size, and parameter checks |
| `php_function_quality` | Lizard-backed function length and complexity thresholds |
| `semgrep_analyze` | Includes potential PHP performance and maintainability patterns |
| `php_unused_dependencies` | Finds Composer requirements with no matching PHP namespace use |

The PHP-specific analyzers are enabled automatically in PHP scans when their entries are absent.
`php_unused_dependencies` follows this default too: it is on when its entry is absent, and an
explicit `"enabled": false` disables it. It reads `require` and `require-dev` from
`composer.json` and needs either `composer.lock` or `vendor/composer/installed.json` to map
packages to PSR-4/PSR-0 namespaces. Its defaults scan project PHP files for regular requirements
and `tests`/`test` for development requirements; configure `scan_paths` for another layout.
Use `ignore_packages` for packages used without namespace references and
`ignore_tool_packages` to control automatic exemptions for Composer binaries and plugins. See
the [unused dependencies guide](../analyzers/unused_dependencies.md) for all options and
limitations.

PHPMD 3 is bundled in the analyzer's `php/composer.json` development dependencies and is found
under `php/vendor/bin` after the Composer setup above. If that bundled executable is missing, the
analyzer retains its external fallback: a `phpmd` on `PATH`, a project-local Composer executable
under the analyzed project's `vendor/bin` (including Composer's Windows `.bat` launcher), the
configured settings path, or the interactive path prompt. To use PHPMD installed by a PHP project,
run `composer require --dev phpmd/phpmd` in that project; the analyzer discovers its `vendor/bin`
launcher automatically after PATH and `node_modules/.bin` lookups. If PHPMD is still unavailable,
the analyzer reports a failure rather than treating the check as clean. Semgrep remains an optional
external tool; missing tools are reported as analyzer failures. Lizard is included with the
analyzer's Python dependencies.

Set an analyzer's `enabled` field to `false` in the project rules file to opt out. Each function
metric's `warning` and `error` limits are configurable, and path exceptions can tune thresholds
for individual files. Semgrep's PHP checks have independent switches, severity overrides, path
exclusions, and configurable repository receiver and lookup-method regular expressions; see
[semgrep_analyze](../analyzers/semgrep_analyze.md). The receiver and method patterns reduce noise
but cannot prove a database operation, so those reports are potential risks to review. The
function quality analyzer estimates cognitive complexity and nesting from source text. This
release includes deterministic checks only; it does not send source code to an AI service.

## Example Configuration

Create a `code_analysis_rules.json` file in your project:

```json
{
  "log_level": "all",
  "max_lines_per_file": {
    "enabled": true,
    "warning": 300,
    "error": 500
  },
  "pmd_duplicates": {
    "enabled": true,
    "minimum_tokens": 100,
    "exclude_patterns": {
      "php": ["vendor/**", "node_modules/**", ".git/**"]
    }
  },
  "pmd_similar_code": {
    "enabled": false,
    "minimum_tokens": 100,
    "ignore_identifiers": true,
    "ignore_literals": true,
    "ignore_annotations": false,
    "exclude_patterns": {
      "php": ["vendor/**", "node_modules/**", ".git/**"]
    }
  },
  "phpstan_analyze": {
    "enabled": true,
    "level": 5,
    "bootstrap_files": ["tools/phpstan-bootstrap.php"],
    "exclude_patterns": ["vendor/**", "node_modules/**", ".git/**"]
  },
  "php_cs_fixer": {
    "enabled": true,
    "rules": "@PSR12",
    "exclude_paths": ["vendor", "node_modules", ".git"]
  },
  "intelephense_analyze": {
    "enabled": true,
    "min_severity": "warning",
    "timeout": 5,
    "exclude_patterns": ["vendor/**", "node_modules/**", ".git/**"],
    "ignore_unused_underscore": true
  }
}
```

## PHPStan Configuration

| Option | Description | Default |
|--------|-------------|---------|
| `level` | Analysis strictness (0-9, higher = stricter) | 5 |
| `memory_limit` | PHP memory limit passed via `--memory-limit` (also applies to parallel workers) | `1G` |
| `config_file` | Optional PHPStan NEON config to include before generated analyzer settings | unset |
| `bootstrap_files` | Optional PHP files loaded by PHPStan before analysis, usually for autoload setup | `[]` |
| `exclude_patterns` | Glob patterns to exclude from analysis (missing dirs are tolerated) | `[]` |
| `analyze_path` | Specific path to analyze within project | project root |

Use `bootstrap_files` when PHPStan needs project autoload context. Use
`config_file` when a project already has a full PHPStan NEON config. The analyzer
merges these settings into its generated temporary config, so `exclude_patterns`
still work.

### PHPStan Levels

| Level | Description |
|-------|-------------|
| 0 | Basic checks (unknown classes, functions, methods) |
| 1 | Possibly undefined variables, unknown magic methods |
| 2 | Unknown methods on all expressions (not just $this) |
| 3 | Return types, types assigned to properties |
| 4 | Basic dead code checking |
| 5 | Arguments and return types (recommended) |
| 6 | Report missing typehints |
| 7 | Report partially wrong union types |
| 8 | Report nullable issues |
| 9 | Be strict about mixed type |

## Intelephense Configuration

| Option | Description | Default |
|--------|-------------|---------|
| `min_severity` | Minimum severity to report ("error", "warning", "info", "hint") | `warning` |
| `timeout` | Seconds to wait for diagnostics after indexing | `5` |
| `include_paths` | Extra directories indexed for symbols only, relative to `--path` or absolute; never reported | `[]` |
| `exclude_patterns` | Glob patterns to exclude from analysis | `[]` |
| `ignore_unused_underscore` | Filter out unused `$_xxx` variable hints | `true` |

### Severity Levels

| Level | Description |
|-------|-------------|
| `error` | Critical issues that prevent code from working |
| `warning` | Potential problems that should be addressed |
| `info` | Informational messages |
| `hint` | Suggestions for improvement |

### Prerequisites

Intelephense must be installed globally:

```bash
npm install -g intelephense
```

Install or update the helper package in the cli-code-analyzer checkout with `venv\\Scripts\\pip install --upgrade --force-reinstall -r requirements.txt`.

For a content checkout analyzed with `--path .`, configure `"include_paths": ["../src", "../vendor"]`. These directories provide symbols but are not report targets; changed-file and single-file paths remain relative to `--path`.

## PHP-CS-Fixer Configuration

Under `--only-changed` or `--file`, PHP-CS-Fixer checks only the changed `.php` files inside its configured `analyze_path`; the PHP-CS-Fixer configuration's excludes still apply. It is skipped when no selected PHP file is inside that path.

| Option | Description | Default |
|--------|-------------|---------|
| `rules` | Coding standard to enforce | `@PSR12` |
| `exclude_paths` | Directory paths (no globs) written into the generated `.php-cs-fixer.dist.php` Finder `->exclude([...])`. A bare name (`node_modules`) matches at any depth, a path with a slash (`application/var`) matches that relative sub-path. `exclude_patterns` is **not** read by this rule. | `["vendor", ".git"]` |
| `line_ending` | `auto`, `lf` or `crlf`. `lf`/`crlf` are enforced by the `line_ending` fixer. `auto` writes LF (what git stores) into the generated config and reads the git config: when git normalizes line endings on commit (`core.autocrlf=true`/`input` or `core.eol=crlf`) `line_ending` fixes are left out of the report, because a Windows checkout mixes CRLF files from git with LF files written by editors/tools and git converts both. The fixer itself stays enabled so the whitespace fixers see consistent line endings; otherwise LF is enforced and reported. Also used by `php_fixer.py` through the generated config | `auto` |
| `managed` | Set to `false` to stop the analyzer from creating/updating `.php-cs-fixer.dist.php`. The generated config is rewritten whenever `rules`, `exclude_paths` or `line_ending` change; a config without the analyzer's `// Auto-generated by cli-code-analyzer` header is never overwritten | `true` |

### Common Rule Sets

| Rule Set | Description |
|----------|-------------|
| `@PSR12` | PSR-12 coding standard (recommended) |
| `@PSR2` | PSR-2 coding standard |
| `@Symfony` | Symfony coding standard |
| `@PhpCsFixer` | PHP-CS-Fixer's own style |

## Exclusion Patterns

Common patterns to exclude from analysis:

| Pattern | Purpose |
|---------|---------|
| `vendor/**` | Composer dependencies |
| `node_modules/**` | npm dependencies |
| `.git/**` | Git repository data |
| `storage/**` | Laravel storage directory |
| `bootstrap/cache/**` | Laravel cache |

## Example Batch Files (Windows)

Create a `tools` subfolder in your project and place the batch files there.

> **Note:** Do not add `pause` at the end of batch files. These scripts are designed to be called by other tools and `pause` would block execution.

### Config File

Create `tools/analyze_code_config.example.bat` (commit this to version control):

```batch
@echo off
REM Copy this file to analyze_code_config.bat and set your local paths
set CLI_ANALYZER_PATH=D:\GIT\BenjaminKobjolke\cli-code-analyzer
set LANGUAGE=php
```

Then copy it to `tools/analyze_code_config.bat` and set your actual `CLI_ANALYZER_PATH`. Add `tools/analyze_code_config.bat` to `.gitignore` since it contains machine-specific paths.

### Analyze Code

Create `tools/analyze_code.bat`:

```batch
@echo off
if not exist "%~dp0analyze_code_config.bat" (
    echo ERROR: analyze_code_config.bat not found.
    echo Copy analyze_code_config.example.bat to analyze_code_config.bat and set your CLI_ANALYZER_PATH and LANGUAGE.
    exit /b 1
)
call "%~dp0analyze_code_config.bat"
cd /d "%~dp0.."

"%CLI_ANALYZER_PATH%\venv\Scripts\python.exe" "%CLI_ANALYZER_PATH%\main.py" --language %LANGUAGE% --path "." --verbosity minimal --output "code_analysis_results" --maxamountoferrors 50 --rules "code_analysis_rules.json"

cd /d "%~dp0"
```

### Auto-Fix Code Style

Create `tools/fix_php_issues.bat`:

```batch
@echo off
if not exist "%~dp0analyze_code_config.bat" (
    echo ERROR: analyze_code_config.bat not found.
    echo Copy analyze_code_config.example.bat to analyze_code_config.bat and set your CLI_ANALYZER_PATH and LANGUAGE.
    exit /b 1
)
call "%~dp0analyze_code_config.bat"
cd /d "%~dp0.."

"%CLI_ANALYZER_PATH%\venv\Scripts\python.exe" "%CLI_ANALYZER_PATH%\php_fixer.py" --path "." --rules "code_analysis_rules.json"

cd /d "%~dp0"
```

### Dry Run (Preview Fixes)

Create `tools/fix_php_issues_dry_run.bat` to preview what would be fixed:

```batch
@echo off
if not exist "%~dp0analyze_code_config.bat" (
    echo ERROR: analyze_code_config.bat not found.
    echo Copy analyze_code_config.example.bat to analyze_code_config.bat and set your CLI_ANALYZER_PATH and LANGUAGE.
    exit /b 1
)
call "%~dp0analyze_code_config.bat"
cd /d "%~dp0.."

"%CLI_ANALYZER_PATH%\venv\Scripts\python.exe" "%CLI_ANALYZER_PATH%\php_fixer.py" --path "." --rules "code_analysis_rules.json" --dry-run

cd /d "%~dp0"
```

## CLI Options

### Analyzer (main.py)

| Option | Short | Description | Default |
|--------|-------|-------------|---------|
| `--language` | `-l` | Set to `php` | Required |
| `--path` | `-p` | Path to project directory or file | Required |
| `--rules` | `-r` | Path to rules JSON file | `rules.json` |
| `--verbosity` | `-v` | Output level: `minimal`, `normal`, `verbose` | `normal` |
| `--output` | `-o` | Folder for CSV/TXT reports | None (console) |
| `--loglevel` | `-L` | Filter: `error`, `warning`, `all` | `all` |
| `--maxamountoferrors` | `-m` | Limit violations in CSV | Unlimited |
| `--list-files` | `-f` | List all analyzed file paths after analysis | Off |

### PHP Fixer (php_fixer.py)

| Option | Description | Default |
|--------|-------------|---------|
| `--path` | Path to project directory or file | Required |
| `--rules` | Path to rules JSON file | `code_analysis_rules.json` |
| `--dry-run` | Show changes without applying them | False |

## Troubleshooting

### PHPStan not found

If you get a PHPStan path error:
1. Install dependencies: `cd php && composer install`
2. Or run the analyzer once - it will prompt to configure the PHPStan path
3. Or manually edit `settings.ini` in the cli-code-analyzer directory

### PHP-CS-Fixer not found

If you get a PHP-CS-Fixer path error:
1. Install dependencies: `cd php && composer install`
2. Or run the analyzer once - it will prompt to configure the path
3. Or manually edit `settings.ini` in the cli-code-analyzer directory

### PHP-CS-Fixer hangs with no output

If PHP-CS-Fixer hangs indefinitely, this is usually caused by an interactive prompt asking to create a config file. The analyzer uses `--no-interaction` to prevent this, but if running manually:

```bash
php-cs-fixer fix --dry-run --no-interaction --show-progress=none /path/to/project
```

Key flags to prevent hanging:
- `--no-interaction` - Prevents interactive prompts (config file creation, etc.)
- `--show-progress=none` - Disables progress dots that can cause buffer issues on Windows

### PMD not found

If you get a PMD path error:
1. Run the analyzer once - it will prompt to download/configure PMD
2. Or manually edit `settings.ini` in the cli-code-analyzer directory

### Intelephense not found

If you get an Intelephense import error:
1. Install Intelephense globally: `npm install -g intelephense`
2. Install or update the helper package from the cli-code-analyzer checkout with `venv\\Scripts\\pip install --upgrade --force-reinstall -r requirements.txt`
3. For large projects or include folders, increase the `timeout` value in your configuration

### Exclusions not working

- Use `**/dir/**` (or `dir/**`) to exclude a directory at **any** depth — e.g.
  `**/vendor/**` matches a nested `wp-content/themes/x/vendor/` as well as a
  root-level `vendor/`. Both forms are recursive.
- Use forward slashes `/` in patterns, even on Windows.
- Check your directory name matches the pattern exactly (segment-safe: `vendor`
  will not match a sibling like `vendored-thing/`).
- File discovery reads its exclude list from **`max_lines_per_file.exclude_patterns`**
  (see `analyzer.py`). If files under a nested dependency dir are still scanned,
  add the excludes to that rule — not only to `pmd_duplicates` / `php_cs_fixer`,
  which filter with their own separate lists.

### Memory issues with large projects

The analyzer passes `--memory-limit 1G` to PHPStan by default. If that is not
enough, raise it in your rules file:
```json
"phpstan_analyze": {
  "memory_limit": "2G"
}
```

## Auto-Fix Workflow

The recommended workflow for PHP projects:

1. **Analyze** - Find issues:
   ```bash
   python main.py --language php --path . --rules code_analysis_rules.json
   ```

2. **Auto-fix** - Fix code style issues:
   ```bash
   python php_fixer.py --path . --rules code_analysis_rules.json
   ```

3. **Re-analyze** - Confirm remaining issues:
   ```bash
   python main.py --language php --path . --rules code_analysis_rules.json
   ```

Note: PHPStan issues require manual fixes as they are logic/type errors, not style issues.
