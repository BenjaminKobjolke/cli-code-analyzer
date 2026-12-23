from dependency_audit.models import Advisory, Ecosystem, ReleaseEvidence, ReleaseStatus
from dependency_audit.release_check import decide_release, with_release_evidence


def test_decide_release_finds_first_unaffected_version():
    def affected(version):
        return version <= (13, 0, 0)

    evidence = decide_release((13, 0, 0), {"13.0.0": (13, 0, 0), "13.1.0": (13, 1, 0)}, [affected])
    assert evidence == ReleaseEvidence(ReleaseStatus.AVAILABLE, "13.1.0", None)


def test_decide_release_reports_unreleased_when_all_newer_versions_affected():
    evidence = decide_release(1, {"2.0": 2}, [lambda version: version <= 2])
    assert evidence.release_status is ReleaseStatus.UNRELEASED
    assert "2.0" in evidence.release_reason


def test_release_check_failure_keeps_advisory_as_unknown():
    advisory = Advisory(Ecosystem.PYTHON, "pillow", "13.0.0", None, "CVE-X", "summary", "url")
    result = with_release_evidence([advisory], lambda _: (_ for _ in ()).throw(ValueError("registry failed")))
    assert result[0].release.release_status is ReleaseStatus.UNKNOWN
    assert result[0].release.release_reason == "registry failed"
