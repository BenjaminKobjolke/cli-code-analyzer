"""Emit bounded, live timing records for a CLI result-cache request."""

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from enum import StrEnum
from time import perf_counter

from logger import Logger

_RECORD_LIMIT = 200


class CachePhase(StrEnum):
    """Operations measured independently of one another."""

    INITIAL_DISCOVERY = "initial-discovery"
    INITIAL_INPUT_CAPTURE = "initial-input-capture"
    LOOKUP = "lookup"
    POST_RUN_DISCOVERY = "post-run-discovery"
    POST_RUN_INPUT_CAPTURE = "post-run-input-capture"
    SQLITE_SAVE = "sqlite-save"


class CacheOutcome(StrEnum):
    """Results that can be included in a timing record."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    HIT = "hit"
    MISS = "miss"
    SAVED = "saved"
    FAILED = "failed"


class PublicationSkip(StrEnum):
    """Reasons a fresh result was not published."""

    FAILED_TOOLS = "failed-tools"
    INPUTS_UNAVAILABLE = "inputs-unavailable"
    INPUTS_CHANGED = "inputs-changed"
    PUBLICATION_FAILED = "publication-failed"


@dataclass
class StageCompletion:
    """Outcome to report when the measured operation returns."""

    outcome: CacheOutcome


@dataclass
class CacheStageTiming:
    """Keep the request's lookup result available to later records."""

    logger: Logger
    _lookup: CacheOutcome | None = field(default=None, init=False)

    def skip_publication(self, reason: PublicationSkip) -> None:
        """Record a publication decision without a SQLite duration."""
        self._emit(f"publication skipped reason={reason}")

    def _finish(self, phase: CachePhase, outcome: CacheOutcome, started: float) -> None:
        elapsed = perf_counter() - started
        self._emit(f"{phase} done outcome={outcome} elapsed={elapsed:.3f}s")
        if phase is CachePhase.LOOKUP:
            self._lookup = outcome

    def _emit(self, record: str) -> None:
        lookup = f" lookup={self._lookup}" if self._lookup is not None else ""
        # A closed output pipe must not mask the cache operation's outcome.
        with suppress(OSError, ValueError):
            self.logger.info(f"Cache timing: {record}{lookup}"[:_RECORD_LIMIT], flush=True)


@contextmanager
def cache_stage(
    timing: CacheStageTiming | None, phase: CachePhase, outcome: CacheOutcome = CacheOutcome.AVAILABLE,
) -> Iterator[StageCompletion]:
    """Measure a stage when the caller supplied a request recorder."""
    completion = StageCompletion(outcome)
    if timing is None:
        yield completion
        return
    timing._emit(f"{phase} start")
    started = perf_counter()
    try:
        yield completion
    except BaseException:
        timing._finish(phase, CacheOutcome.FAILED, started)
        raise
    else:
        timing._finish(phase, completion.outcome, started)
