"""Version ordering and advisory range parsing for release evidence."""

import re
from collections.abc import Callable

from dependency_audit.command import AuditToolError

RANGE_BOUNDARIES = ("introduced", "fixed", "last_affected")
PubIdentifiers = tuple[tuple[int, int, str], ...]


def _pub_identifiers(text: str | None) -> PubIdentifiers:
    # Numeric identifiers compare as numbers and sort before alphanumeric ones.
    return tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in text.split(".")) if text else ()


def parse_pub_version(text: str) -> tuple[tuple[int, int, int], int, PubIdentifiers, PubIdentifiers, bool]:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+([0-9A-Za-z.-]+))?", text)
    if not match:
        raise AuditToolError(f"unsupported pub version: {text}")
    major, minor, patch = (int(match.group(i)) for i in (1, 2, 3))
    stable = match.group(4) is None
    return (major, minor, patch), int(stable), _pub_identifiers(match.group(4)), _pub_identifiers(match.group(5)), stable


def parse_composer_version(text: str) -> tuple[tuple[int, int, int, int], int, int]:
    value = text.removeprefix("v")
    match = re.fullmatch(r"(\d+(?:\.\d+){0,3})(?:[-.]?(dev|alpha|beta|rc)(\d*)|[-.]?p(\d+))?", value, re.I)
    if not match:
        raise AuditToolError(f"unsupported Composer version: {text}")
    numbers = tuple(int(part) for part in match.group(1).split("."))
    padded = (*numbers, *(0 for _ in range(4 - len(numbers))))
    phase = (match.group(2) or "stable").lower()
    order = {"dev": 0, "alpha": 1, "beta": 2, "rc": 3, "stable": 4}
    return padded, order[phase], int(match.group(3) or match.group(4) or 0)


def _names_other_package(item: dict[str, object], package: str) -> bool:
    details = item.get("package")
    name = details.get("name") if isinstance(details, dict) else None
    return bool(name) and name.lower().replace("_", "-") != package.lower().replace("_", "-")


def _has_boundary(event: object) -> bool:
    return isinstance(event, dict) and any(event.get(key) is not None for key in RANGE_BOUNDARIES)


def _range_events(item: dict[str, object]) -> list[list[dict[str, str]]]:
    raw_ranges = item.get("ranges")
    if not isinstance(raw_ranges, list) or not raw_ranges:
        raise AuditToolError("advisory has no usable version range")
    ranges = []
    for raw in raw_ranges:
        if not isinstance(raw, dict) or raw.get("type") not in ("ECOSYSTEM", "SEMVER"):
            continue
        events = raw.get("events", [])
        if not isinstance(events, list) or not events:
            raise AuditToolError("advisory has invalid range events")
        if not all(_has_boundary(event) for event in events):
            raise AuditToolError("advisory has a range event without a version boundary")
        ranges.append(events)
    return ranges


def _events_affect(events: list[dict[str, str]], version: object, parse: Callable[[str], object]) -> bool:
    active = False
    for event in events:
        if event.get("introduced") is not None:
            active = event["introduced"] == "0" or version >= parse(event["introduced"])
        elif event.get("fixed") is not None:
            if active and version < parse(event["fixed"]):
                return True
            active = False
        else:
            if active and version <= parse(event["last_affected"]):
                return True
            active = False
    return active


def osv_range(affected: list[dict[str, object]], package: str, parse: Callable[[str], object]) -> Callable[[object], bool]:
    ranges = [events for item in affected if not _names_other_package(item, package) for events in _range_events(item)]
    if not ranges:
        raise AuditToolError("advisory has no usable version range")

    def affects(version: object) -> bool:
        return any(_events_affect(events, version, parse) for events in ranges)
    return affects


def composer_range(constraint: str) -> Callable[[object], bool]:
    alternatives = re.split(r"\s*\|\|?\s*", constraint)
    parsed: list[list[tuple[str, tuple[tuple[int, int, int, int], int, int]]]] = []
    for alternative in alternatives:
        terms = re.split(r"\s*,\s*|\s+", alternative.strip())
        rules = []
        for term in terms:
            if not term:
                continue
            match = re.fullmatch(r"(>=|<=|>|<|==|=|!=)?(\*|v?\d+(?:\.\d+){0,3}(?:[-.]?(?:dev|alpha|beta|rc)\d*)?)", term, re.I)
            if not match:
                raise AuditToolError(f"unsupported Composer constraint: {term}")
            if match.group(2) != "*":
                rules.append((match.group(1) or "=", parse_composer_version(match.group(2))))
        parsed.append(rules)

    def affects(candidate: object) -> bool:
        return any(all({">=": candidate >= target, "<=": candidate <= target, ">": candidate > target,
                        "<": candidate < target, "=": candidate == target, "==": candidate == target,
                        "!=": candidate != target}[op] for op, target in rules) for rules in parsed)
    return affects
