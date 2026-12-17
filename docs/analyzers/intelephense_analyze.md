# Intelephense Analyzer

## Overview

The Intelephense analyzer checks PHP code for errors, warnings, and hints using Intelephense - a high-performance PHP language server. It provides real-time diagnostics including undefined variables, type errors, unused code, and more.

## Supported Languages

PHP only.

## Dependencies

**Intelephense** must be installed globally via npm:

```bash
npm install -g intelephense
```

The helper package is installed from the Git repository listed in `requirements.txt`. After upgrading it, reinstall the analyzer requirements in the consuming cli-code-analyzer checkout.

## Configuration

```json
{
  "intelephense_analyze": {
    "enabled": true,
    "min_severity": "warning",
    "timeout": 5,
    "include_paths": [],
    "exclude_patterns": [
      "vendor/**",
      "node_modules/**",
      ".git/**"
    ],
    "ignore_unused_underscore": true
  }
}
```

### Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enabled` | boolean | false | Enable/disable this analyzer |
| `min_severity` | string | "warning" | Minimum severity to report ("error", "warning", "info", "hint") |
| `timeout` | number | 5 | Seconds to wait for diagnostics after indexing |
| `include_paths` | array | `[]` | Extra directories indexed for symbols only, relative to `--path` or absolute; never reported |
| `exclude_patterns` | array | [] | Glob patterns to exclude from analysis |
| `ignore_unused_underscore` | boolean | true | Filter out unused `$_xxx` variable hints |

### Severity Levels

| Level | Description |
|-------|-------------|
| `error` | Critical issues that prevent code from working |
| `warning` | Potential problems that should be addressed |
| `info` | Informational messages |
| `hint` | Suggestions for improvement |

## Output Format

### Console
```
Running Intelephense check...
Intelephense found 12 issue(s)
Intelephense report saved to: code_analysis_results/intelephense_analyze.csv
```

### CSV Output (`intelephense_analyze.csv`)

| Column | Description |
|--------|-------------|
| file | Relative file path |
| line | Line number (1-indexed) |
| column | Column number (1-indexed) |
| severity | error, warning, info, or hint |
| message | Description of the issue |

## Severity Mapping

| Intelephense | cli-code-analyzer |
|--------------|-------------------|
| error | ERROR |
| warning | WARNING |
| info | INFO |
| hint | INFO |

## Example Usage

```bash
# Analyze PHP project
python main.py --language php --path ./src --rules rules.json

# With output to specific folder
python main.py --language php --path ./src --rules rules.json --output ./reports

# Filter by log level (errors only)
python main.py --language php --path ./src --rules rules.json --verbosity error

# Resolve parent Composer source and vendor symbols while analyzing this content root
python main.py --language php --path . --rules rules.json
```

For the content example above, configure `"include_paths": ["../src", "../vendor"]`. Install the helper update in the cli-code-analyzer checkout with `venv\\Scripts\\pip install --upgrade --force-reinstall -r requirements.txt`.

## Notes

- Intelephense executes once per analysis run (project-wide, not per-file)
- The analyzer starts an LSP server, indexes all PHP files, then collects diagnostics
- Under `--only-changed` or `--file`, it still indexes the whole project but reports diagnostics only for the selected files. It is skipped when no selected PHP file is outside `exclude_patterns`.
- `include_paths` entries are directories indexed for symbol resolution only. Invalid entries fail the rule. `--only-changed`, `--file` and `exclude_patterns` remain relative to `--path`.
- The `timeout` setting controls how long to wait for the LSP to process all files
- For large projects or larger include folders, you may need to increase the timeout value
- The `ignore_unused_underscore` option filters hints about intentionally unused variables (e.g., `$_response`)
- Findings in the analyzer-generated `.php-cs-fixer.dist.php` are always skipped; no `exclude_patterns` entry is needed
- Can be used alongside PHPStan for complementary static analysis coverage
