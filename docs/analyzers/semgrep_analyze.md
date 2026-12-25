# semgrep_analyze

## Overview

Project-wide pattern scanning using [semgrep](https://github.com/semgrep/semgrep). Ships with bundled rules in `semgrep_rules/` that flag complex boolean conditions (3+ operands), e.g. `if (a && b && c)`, plus potential PHP performance and maintainability risks. Registered for flutter, python, php, csharp, javascript and svelte (semgrep scans the `.js`/`.ts` files of Svelte projects, not `.svelte` markup). Not available for AutoHotkey.

Note: Dart is an *experimental* language in semgrep Community Edition — parsing works well in practice (~100% parsed lines on real Flutter projects) but very new syntax may be skipped.

## Dependencies

```bash
pip install semgrep
```

Semgrep runs natively on Windows (no WSL/Docker needed) since the Fall 2025 release. Path resolution: PATH → the analyzer venv's `Scripts`/`bin` dir (so `venv\Scripts\python.exe -m pip install semgrep` works without activating the venv) → `settings.ini` (`[semgrep] semgrep_path`) → interactive prompt.

## Configuration

```json
"semgrep_analyze": {
  "enabled": true,
  "config": null,
  "exclude_patterns": ["node_modules", ".venv", "venv", "vendor", "build", "dist", ".dart_tool", "*.g.dart", "*.freezed.dart"]
}
```

## Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enabled` | bool | `true` | Enable/disable the analyzer |
| `config` | string \| null | `null` | Semgrep `--config` value. `null` = bundled `semgrep_rules/` directory. Accepts a path (relative to `--path` or absolute) to a YAML file/directory, or a semgrep registry ref like `"p/default"` (needs network) |
| `exclude_patterns` | array | see above | Name globs (`venv`, `*.g.dart`) or path globs (`**/venv/**`), each passed to semgrep as `--exclude=<pattern>`. See [Exclude patterns](#exclude-patterns) |

### Exclude patterns

In a full scan semgrep itself matches the patterns, relative to `--path`:

| Pattern | Skips in a full scan |
|---------|----------------------|
| `tickets/**` | The `tickets` folder at the root only |
| `**/tickets/**`, `**/tickets` or `tickets` | Every `tickets` folder, at the root and nested |
| `*.g.dart` | Matching files in every folder |

Under `--file` / `--only-changed` semgrep receives explicit files and does not apply its excludes to
them. The analyzer's shared file matcher filters the files first, with two differences: `tickets/**`
also skips nested `tickets` folders, and `tickets` and `**/tickets` do not skip a folder's files. Use
`**/tickets/**` to skip a folder everywhere in both modes.

### PHP rule options

These options apply to the bundled PHP rules when `config` is `null`. `php_exclude_patterns`
adds PHP-specific Semgrep excludes. The receiver and method entries are regular-expression
alternatives matched case-insensitively; matching both still indicates only a potential database
operation. Receiver expressions must match the full captured name, so use `.*` when matching a
name fragment. A method name by itself never establishes database access.

```json
"semgrep_analyze": {
  "enabled": true,
  "config": null,
  "php_exclude_patterns": ["vendor"],
  "repository_receiver_patterns": [".*(repo|repository|entitymanager|manager|database|connection|\\bdb\\b).*"],
  "repository_method_patterns": ["^(findbyid|findactivebyid|findoneby|findby|find|findmany|query|select|execute|fetch|fetchall)$"],
  "php_rules": {
    "php-potential-n-plus-one": true,
    "php-hardcoded-fallback": false
  },
  "php_rule_severity": {
    "php-potential-n-plus-one": "warning",
    "php-duplicate-sensitive-counting": "info"
  }
}
```

Every PHP rule is enabled by default. A missing entry in `php_rules` stays enabled; set an
individual entry to `false` to disable it. Supported rule IDs are `php-potential-n-plus-one`,
`php-nested-database-loop-risk`, `php-repeated-expensive-operation`, `php-repeated-validation`,
`php-many-dependencies`, `php-mixed-responsibilities`, `php-hardcoded-fallback`, and
`php-duplicate-sensitive-counting`. `php_rule_severity` accepts `info`, `warning`, or `error`.
When a custom Semgrep `config` is selected, the receiver and method patterns do not rewrite that
custom ruleset, but rule switches and severity overrides still apply to matching PHP finding IDs.

Violation severity comes from each semgrep rule's `severity:` (INFO/WARNING/ERROR) in the YAML. Log-level filtering and `--maxamountoferrors` apply as usual.

## Bundled rules

`semgrep_rules/complex_boolean.yaml`:

- `complex-boolean-condition` (dart, javascript, typescript, php, csharp): `if ($A && $B && $C) ...` / `if ($A || $B || $C) ...` — matches 3 or more operands (associativity covers longer chains). Mixed `a && b || c` chains are not matched.
- `complex-boolean-condition-python`: same for `and`/`or`.

Add your own rules by dropping more YAML files into `semgrep_rules/`, or point `config` at a project-local rules directory.

PHP findings are hypotheses based on source patterns. A repository-like receiver and a configured
lookup method are required for query-risk rules, but neither proves that a database is contacted.
Repeated-call, fallback, responsibility, and duplicate-count findings also need review in the
surrounding code; safe batching or caching can make similar code intentional.

## Filter mode

Scopeable: under `--file` / `--only-changed`, semgrep receives only the matching changed files (`.py .js .jsx .ts .tsx .php .cs .dart`) as targets.

## CSV Output

`semgrep_analyze.csv` in the output folder:

| Column | Description |
|--------|-------------|
| file | Relative file path |
| line | Line number |
| column | Column number |
| severity | INFO/WARNING/ERROR |
| message | Rule message + `[check_id]` |
