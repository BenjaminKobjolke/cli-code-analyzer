"""Verify bounded cache timing records using a controlled monotonic clock."""

import io

import pytest

import cache_stage_timing
from cache_stage_timing import (
    CacheOutcome,
    CachePhase,
    CacheStageTiming,
    PublicationSkip,
    cache_stage,
)
from logger import Logger


@pytest.mark.parametrize(("phase", "outcome"), [
    (CachePhase.INITIAL_DISCOVERY, CacheOutcome.AVAILABLE),
    (CachePhase.INITIAL_INPUT_CAPTURE, CacheOutcome.UNAVAILABLE),
    (CachePhase.LOOKUP, CacheOutcome.MISS),
    (CachePhase.LOOKUP, CacheOutcome.HIT),
    (CachePhase.POST_RUN_DISCOVERY, CacheOutcome.AVAILABLE),
    (CachePhase.POST_RUN_INPUT_CAPTURE, CacheOutcome.UNAVAILABLE),
    (CachePhase.SQLITE_SAVE, CacheOutcome.SAVED),
])
def test_stage_records_flush_and_measure_only_the_operation(
    monkeypatch: pytest.MonkeyPatch, phase: CachePhase, outcome: CacheOutcome,
) -> None:
    class ObservedStream(io.StringIO):
        def flush(self) -> None:
            flushed.append(self.getvalue().splitlines()[-1])

    flushed: list[str] = []
    now = 15.0
    monkeypatch.setattr(cache_stage_timing, "perf_counter", lambda: now)
    timing = CacheStageTiming(Logger(stream=ObservedStream()))

    with cache_stage(timing, phase) as result:
        assert flushed == [f"Cache timing: {phase.value} start"]
        now += 0.125
        result.outcome = outcome

    assert flushed[-1] == f"Cache timing: {phase.value} done outcome={outcome.value} elapsed=0.125s"
    assert len(flushed) == 2
    assert all(len(line) <= 200 and line.isprintable() for line in flushed)


def test_failed_stage_preserves_exception_and_publication_context(monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = iter([1.0, 1.25, 2.0, 2.5])
    monkeypatch.setattr(cache_stage_timing, "perf_counter", lambda: next(ticks))
    stream = io.StringIO()
    timing = CacheStageTiming(Logger(stream=stream))
    error = OSError("details outside the timing record\n" + "x" * 250)

    with cache_stage(timing, CachePhase.LOOKUP, CacheOutcome.MISS):
        pass
    with pytest.raises(OSError) as exc_info:
        with cache_stage(timing, CachePhase.SQLITE_SAVE, CacheOutcome.SAVED):
            raise error
    timing.skip_publication(PublicationSkip.PUBLICATION_FAILED)

    assert exc_info.value is error
    assert stream.getvalue().splitlines()[-3:] == [
        "Cache timing: sqlite-save start lookup=miss",
        "Cache timing: sqlite-save done outcome=failed elapsed=0.500s lookup=miss",
        "Cache timing: publication skipped reason=publication-failed lookup=miss",
    ]


@pytest.mark.parametrize("quiet", [True, False], ids=["quiet-logger", "no-recorder"])
def test_disabled_timing_emits_no_records(quiet: bool) -> None:
    stream = io.StringIO()
    timing = CacheStageTiming(Logger(quiet=True, stream=stream)) if quiet else None
    with cache_stage(timing, CachePhase.LOOKUP, CacheOutcome.MISS):
        pass
    if timing is not None:
        timing.skip_publication(PublicationSkip.FAILED_TOOLS)

    assert stream.getvalue() == ""
