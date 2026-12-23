"""Bounded public-registry checks for advisory release evidence."""

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

from dependency_audit.command import AuditToolError
from dependency_audit.models import Advisory, ReleaseEvidence, ReleaseStatus


def fetch_json(url: str, payload: dict[str, object] | None = None, accept: str = "application/json", timeout: int = 10) -> object:
    host = urlsplit(url).hostname or "registry"
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=data, headers={"Accept": accept, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as error:
        raise AuditToolError(f"{host} release lookup failed: {error}") from error


def decide_release(installed: object, published: Mapping[str, object], ranges: list[Callable[[object], bool]]) -> ReleaseEvidence:
    if not any(predicate(installed) for predicate in ranges):
        return ReleaseEvidence(ReleaseStatus.UNKNOWN, release_reason="advisory data does not list the installed version as affected")
    newer = sorted((key, text) for text, key in published.items() if key > installed)
    if not newer:
        return ReleaseEvidence(ReleaseStatus.UNRELEASED, release_reason="no newer stable version is published")
    for key, text in newer:
        outcomes = [predicate(key) for predicate in ranges]
        if not any(outcomes):
            return ReleaseEvidence(ReleaseStatus.AVAILABLE, text, None)
        if not all(outcomes):
            return ReleaseEvidence(ReleaseStatus.UNKNOWN, release_reason="advisory records disagree about newer versions")
    return ReleaseEvidence(ReleaseStatus.UNRELEASED, release_reason=f"newest published stable version {newer[-1][1]} is still affected")


def with_release_evidence(advisories: list[Advisory], check: Callable[[Advisory], ReleaseEvidence], clock: Callable[[], float] = time.monotonic) -> list[Advisory]:
    start = clock()
    results = []
    for advisory in advisories:
        if clock() - start >= 45:
            evidence = ReleaseEvidence(ReleaseStatus.UNKNOWN, release_reason="release check time limit reached")
        else:
            try:
                evidence = check(advisory)
            except Exception as error:  # A failed check must never drop an advisory.
                evidence = ReleaseEvidence(ReleaseStatus.UNKNOWN, release_reason=str(error))
        results.append(Advisory(**{**advisory.__dict__, "release": evidence}))
    return results
