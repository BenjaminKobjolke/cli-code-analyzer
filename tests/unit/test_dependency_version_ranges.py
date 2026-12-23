from itertools import pairwise

import pytest

from dependency_audit.command import AuditToolError
from dependency_audit.version_ranges import (
    composer_range,
    osv_range,
    parse_composer_version,
    parse_pub_version,
)


def test_pub_and_composer_version_ordering():
    assert parse_pub_version("1.0.0-rc.1") < parse_pub_version("1.0.0")
    assert parse_pub_version("1.0.0+build") > parse_pub_version("1.0.0")
    assert parse_composer_version("v1.2") == parse_composer_version("1.2.0.0")
    assert parse_composer_version("1.0.0-RC1") < parse_composer_version("1.0.0")
    assert parse_composer_version("1.0.0") < parse_composer_version("1.0.0-p1")


def test_osv_and_composer_ranges():
    affects = osv_range([{"package": {"name": "demo"}, "ranges": [{"type": "ECOSYSTEM", "events": [
        {"introduced": "0"}, {"fixed": "2.0"}, {"introduced": "3.0"}, {"last_affected": "3.2"}
    ]}]}], "demo", lambda value: tuple(map(int, value.split("."))))
    assert affects((1, 0)) and not affects((2, 0)) and affects((3, 2)) and not affects((3, 3))
    constraint = composer_range(">=5.4.0,<5.4.59|>=6.4.0,<6.4.53")
    versions = ("5.4.58", "5.4.59", "6.4.52")
    assert [constraint(parse_composer_version(version)) for version in versions] == [True, False, True]


def test_pub_identifiers_follow_semantic_order():
    ordered = ["1.0.0-1", "1.0.0-rc", "1.0.0-rc.2", "1.0.0-rc.10", "1.0.0-rc.beta", "1.0.0", "1.0.0+2", "1.0.0+10"]
    assert all(parse_pub_version(lower) < parse_pub_version(higher) for lower, higher in pairwise(ordered))


def test_osv_range_compares_pub_prereleases_numerically():
    affects = osv_range([{"ranges": [{"type": "SEMVER", "events": [
        {"introduced": "0", "fixed": None}, {"introduced": None, "fixed": "1.0.0-rc.10"}
    ]}]}], "demo", parse_pub_version)
    assert affects(parse_pub_version("1.0.0-rc.2"))
    assert not affects(parse_pub_version("1.0.0-rc.10"))


@pytest.mark.parametrize("event", [{}, {"introduced": None, "fixed": None, "last_affected": None}, {"limit": "2.0.0"}, None])
def test_osv_range_rejects_event_without_boundary(event):
    affected = [{"ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, event]}]}]
    with pytest.raises(AuditToolError, match="range event"):
        osv_range(affected, "demo", parse_pub_version)


def test_unknown_range_syntax_is_rejected():
    try:
        composer_range("^1.0")
    except AuditToolError:
        pass
    else:
        raise AssertionError("unsupported Composer syntax was accepted")
