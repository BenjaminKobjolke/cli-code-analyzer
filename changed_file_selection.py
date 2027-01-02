"""Select files changed in Git for an analysis run."""

import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import git_changes
from cache_stage_timing import CachePhase, CacheStageTiming, cache_stage
from file_discovery import FileDiscovery
from path_utils import to_relative_posix


@dataclass(frozen=True)
class ChangedFileSelection:
    """Changed-file filters, discovered candidates, and their selection timings."""

    filter_files: set[str]
    discovered_files: list[Path]
    changed_file_selection_seconds: float
    candidate_discovery_seconds: float


def select_changed_files(
    path: str,
    languages: list[str],
    discovery: FileDiscovery,
    timing: CacheStageTiming | None = None,
) -> ChangedFileSelection:
    """Discover language candidates and select the ones changed in Git."""
    base_path_resolved = Path(path).resolve()
    repo_root = git_changes.find_repo_root(base_path_resolved)
    if repo_root is None:
        print(
            f"Error: --only-changed requires a git repo; '{path}' is not inside one",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        changed = git_changes.get_changed_files(
            repo_root,
            git_changes.changed_since_from_env(),
        )
    except git_changes.GitNotAvailableError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)

    # Reuse FileDiscovery for extension + exclusion filtering.
    with cache_stage(timing, CachePhase.INITIAL_DISCOVERY):
        discovery_started = perf_counter()
        discovered_files = discovery.discover()
        candidate_discovery_seconds = perf_counter() - discovery_started

    matching_started = perf_counter()
    discovered_set = {candidate.resolve() for candidate in discovered_files}
    matching = changed & discovered_set
    if not matching:
        # Bypass logger (quiet mode swallows info) — user needs to see this.
        print(
            f"No changed files for language(s) {', '.join(languages)} under {path}",
            file=sys.stderr,
        )
        sys.exit(0)

    filter_files = {to_relative_posix(candidate, base_path_resolved) for candidate in matching}
    changed_file_selection_seconds = perf_counter() - matching_started
    return ChangedFileSelection(
        filter_files=filter_files,
        discovered_files=discovered_files,
        changed_file_selection_seconds=changed_file_selection_seconds,
        candidate_discovery_seconds=candidate_discovery_seconds,
    )
