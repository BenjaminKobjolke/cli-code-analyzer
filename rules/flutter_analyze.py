"""
Flutter analyze rule for Flutter code analysis
"""

import csv
import re
from pathlib import Path
from typing import Any

import yaml

from models import RuleResult, Severity, Violation
from rules.context import RuleContext
from rules.dart_package_rule import DartPackageRule


class FlutterAnalyzeRule(DartPackageRule):
    """Rule to analyze Flutter code using flutter analyze"""

    rule_name = 'flutter_analyze'

    def __init__(self, ctx: RuleContext):
        super().__init__(ctx)
        self.project_root = None

    def _run_package(self, _file_path: Path) -> RuleResult:
        self.logger.info("\nRunning flutter analyze...")

        if not self._is_flutter_project():
            self.logger.info("Not a Flutter project (no flutter dependency in pubspec.yaml)")
            return self._skipped("not a Flutter project (no flutter dependency in pubspec.yaml)")

        flutter_cmd = self._get_flutter_command()
        if not flutter_cmd:
            return self._failed("Flutter executable not found")

        return self._run_flutter_analyze(flutter_cmd)

    def _is_flutter_project(self) -> bool:
        """Check if project has flutter dependency in pubspec.yaml."""
        self.project_root = self._find_pubspec()
        if not self.project_root:
            self.logger.warning(f"Warning: pubspec.yaml not found in {self.base_path} or parent")
            return False

        try:
            with open(self.project_root / 'pubspec.yaml', encoding='utf-8') as f:
                pubspec_data = yaml.safe_load(f)
            if not pubspec_data:
                return False
            deps = pubspec_data.get('dependencies', {})
            dev_deps = pubspec_data.get('dev_dependencies', {})
            return 'flutter' in deps or 'flutter' in dev_deps
        except Exception as e:
            self.logger.warning(f"Warning: Could not parse pubspec.yaml: {e}")
            return False

    def _run_flutter_analyze(self, flutter_cmd: list[str]) -> RuleResult:
        """Execute flutter analyze and return parsed violations."""
        try:
            commands = self._scoped_commands(
                [*flutter_cmd, 'analyze'], ('.dart',), path_base=self.project_root or self.base_path
            )
            if commands is None:
                return self._ok([])
            violations = []
            for command in commands:
                result = self._run_subprocess(command, self.project_root or self.base_path)
                output = result.stdout if result.stdout.strip() else result.stderr
                batch = self._parse_flutter_text_output(output)
                if result.returncode != 0 and not batch:
                    return self._failed(f"flutter analyze failed (exit {result.returncode}): {output.strip()[:300]}")
                violations.extend(batch)
            violations = self._filter_violations_by_log_level(violations)

            self.logger.info(f"Flutter analyze found {len(violations)} issue(s)" if violations else "Flutter analyze: No issues found")

            if self.output_folder and violations:
                self._write_csv_output(self.output_folder / 'flutter_analyze.csv', violations)

            return self._ok(violations)
        except Exception as e:
            err_msg = "Flutter executable not found" if isinstance(e, FileNotFoundError) else str(e)
            self.logger.error(f"Error running flutter analyze: {err_msg}")
            return self._failed(f"error running flutter analyze: {err_msg}")

    def _parse_flutter_text_output(self, output: str) -> list[Violation]:
        """Parse flutter analyze text output (severity - message - path:line:col - code) into violations."""
        violations = []
        if not output or not output.strip():
            return violations

        main_pattern = re.compile(
            r'^\s*(warning|info|error)\s+-\s+(.+?)\s+-\s+(.+?):(\d+):(\d+)\s+-\s+(\S+)\s*$', re.IGNORECASE)
        continuation_pattern = re.compile(
            r'^\s+(info|warning|error)\s+-\s+(.+?)\s+-\s*$', re.IGNORECASE)

        current_violation = None
        current_message_parts = []

        for line in output.split('\n'):
            main_match = main_pattern.match(line)
            if main_match:
                if current_violation:
                    current_violation['message'] = ' '.join(current_message_parts)
                    violations.append(self._create_violation(current_violation))
                severity_str, message, file_path, line_num, col_num, code = main_match.groups()
                current_violation = {
                    'severity': severity_str, 'message': message, 'file_path': file_path,
                    'line': int(line_num), 'column': int(col_num), 'code': code
                }
                current_message_parts = [message.strip()]
                continue

            continuation_match = continuation_pattern.match(line)
            if continuation_match and current_violation:
                current_message_parts.append(continuation_match.group(2).strip())

        if current_violation:
            current_violation['message'] = ' '.join(current_message_parts)
            violations.append(self._create_violation(current_violation))

        return violations

    def _create_violation(self, data: dict[str, Any]) -> Violation:
        """Create a Violation object from parsed data dict."""
        try:
            rel_path = self._workspace_relative(data['file_path'])
            if rel_path is None:
                file_path = Path(data['file_path'])
                rel_path = (str(file_path.resolve().relative_to(self.project_root))
                            if self.project_root else self._get_relative_path(file_path))
        except Exception:
            rel_path = data['file_path']

        return Violation(
            file_path=rel_path, rule_name='flutter_analyze',
            severity=self._map_severity(data['severity']),
            message=f"{data['message']} ({data['code']}) at line {data['line']}, column {data['column']}"
        )

    def _write_csv_output(self, output_file: Path, violations: list[Violation]):
        """Write flutter analyze results to CSV, sorted by severity, limited by max_errors."""
        try:
            if not violations:
                return

            violation_data = []
            for v in violations:
                line_m = re.search(r'at line (\d+)', v.message)
                col_m = re.search(r'column (\d+)', v.message)
                code_m = re.search(r'\(([^)]+)\) at line', v.message)
                code = code_m.group(1) if code_m else 'unknown'
                base_msg = v.message.split(f'({code})')[0].strip() if code_m else v.message
                sev_order = {Severity.ERROR: 0, Severity.WARNING: 1}.get(v.severity, 2)
                violation_data.append({
                    'file': v.file_path, 'line': int(line_m.group(1)) if line_m else 0,
                    'column': int(col_m.group(1)) if col_m else 0, 'severity': v.severity.name,
                    'code': code, 'message': base_msg, 'severity_order': sev_order
                })

            if self.max_errors and len(violation_data) > self.max_errors:
                violation_data.sort(key=lambda x: (x['severity_order'], x['file'], x['line']))
                violation_data = violation_data[:self.max_errors]

            with open(output_file, 'w', encoding='utf-8', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['file', 'line', 'column', 'severity', 'code', 'message'])
                for d in violation_data:
                    writer.writerow([d['file'], d['line'], d['column'], d['severity'], d['code'], d['message']])

            self.logger.info(f"Flutter analyze report saved to: {output_file}")

        except Exception as e:
            self.logger.error(f"Error writing flutter analyze CSV file: {e}")
