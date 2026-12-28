"""Share Dart and Flutter command selection between rules and cache inspection."""

import re
import shutil
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from rules.context import ToolPathResolver

FVM_DIRECTORY = Path(".fvm")
FVM_CONFIG = Path(".fvmrc")
FVM_LEGACY_CONFIG = FVM_DIRECTORY / "fvm_config.json"
FVM_SDK_LINK = FVM_DIRECTORY / "flutter_sdk"
SDK_VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.\-+]+)?")


class SdkTool(StrEnum):
    DART = "dart"
    FLUTTER = "flutter"


@dataclass(frozen=True)
class SdkCommand:
    tool: SdkTool
    launcher: Path
    uses_fvm: bool

    def command(self) -> list[str]:
        if self.uses_fvm:
            return [str(self.launcher), self.tool.value]
        return [str(self.launcher)]


def resolve_sdk_command(tool: SdkTool, working_dir: Path | None, tools: ToolPathResolver, *,
                        allow_prompt: bool = True) -> SdkCommand | None:
    """Use a project or inherited FVM selector, then the regular tool lookup."""
    if working_dir is not None and _has_fvm_selector(working_dir):
        fvm = shutil.which("fvm")
        if fvm:
            return SdkCommand(tool, Path(fvm).absolute(), uses_fvm=True)
    direct = tools.resolve(tool.value, allow_prompt=allow_prompt)
    if direct:
        return SdkCommand(tool, Path(direct).absolute(), uses_fvm=False)
    return None


def _has_fvm_selector(working_dir: Path) -> bool:
    return any((directory / FVM_CONFIG).exists() or (directory / FVM_DIRECTORY).is_dir()
               for directory in (working_dir, *working_dir.parents))
