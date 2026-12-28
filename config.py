"""
Configuration loading and validation
"""

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from logger import Logger
from models import LogLevel


class Config:
    """Handles loading and accessing rule configurations"""

    def __init__(self, rules_file: str, logger=None):
        self.rules_file = rules_file
        self.logger = logger or Logger()
        self.rules_hash: str
        self.rules = self._load_rules()

    def _load_rules(self) -> dict[str, Any]:
        """Load rules from JSON file"""
        try:
            data = Path(self.rules_file).read_bytes()
            rules = json.loads(data.decode('utf-8'))
            self.rules_hash = hashlib.sha256(data).hexdigest()
            return rules
        except FileNotFoundError:
            self.logger.error(f"Error: Rules file '{self.rules_file}' not found")
            sys.exit(1)
        except (json.JSONDecodeError, UnicodeError) as e:
            self.logger.error(f"Error: Invalid JSON in rules file: {e}")
            sys.exit(1)

    def get_rule(self, rule_name: str) -> dict[str, Any]:
        """Get configuration for a specific rule"""
        return self.rules.get(rule_name, {})

    def is_exception_growth_enabled(self) -> bool:
        """Whether exception growth tracking is enabled in this rules file."""
        return self.rules.get('exception_growth', True) is not False

    def is_rule_enabled(self, rule_name: str, default_enabled: bool = False) -> bool:
        """Check whether a configured rule is enabled, with an absent-entry default."""
        if rule_name not in self.rules:
            return default_enabled
        return self.get_rule(rule_name).get('enabled', False)

    def get_global_log_level(self) -> str:
        """Get global log level from rules configuration.

        Returns:
            Global log level string ('error', 'warning', or 'all'), or None if not set
        """
        return self.rules.get('log_level')

    def get_global_fail_on(self) -> LogLevel:
        """Get the severity threshold that makes a report fail."""
        value = self.rules.get('fail_on')
        if value is None:
            return LogLevel.ERROR

        try:
            return LogLevel(value)
        except (TypeError, ValueError):
            self.logger.error(
                "Error: Invalid 'fail_on' value. Valid values are: error, warning, all"
            )
            sys.exit(1)

    def get_global_exclude_paths(self) -> list[str]:
        """Directories every analyzer skips (`global_exclude_paths`), bare form."""
        value = self.rules.get('global_exclude_paths')
        return list(value) if isinstance(value, list) else []

    def get_global_max_errors(self) -> int | None:
        """Get the global max-errors cap from rules configuration.

        Caps the number of violations reported per rule/analyzer. The CLI
        flag --maxamountoferrors overrides this when provided.

        Returns:
            Positive integer cap, or None if unset/invalid/non-positive.
        """
        value = self.rules.get('max_errors')
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value if value > 0 else None

    def get_rule_log_level(self, rule_name: str) -> str:
        """Get log level for a specific rule.

        Args:
            rule_name: Name of the rule

        Returns:
            Rule-specific log level string ('error', 'warning', or 'all'), or None if not set
        """
        rule = self.get_rule(rule_name)
        return rule.get('log_level')
