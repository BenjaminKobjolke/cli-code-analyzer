"""Python dependency auditing using uv and pip-audit."""

import re
import subprocess
import tempfile
from functools import cache
from pathlib import Path
from urllib.parse import quote

from packaging.utils import (
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import Version

from dependency_audit.command import (
    AuditToolError,
    parse_json,
    resolve_tool,
    run_tool,
    run_tool_result,
)
from dependency_audit.models import (
    Advisory,
    AuditReport,
    Ecosystem,
    OutdatedPackage,
    StackError,
)
from dependency_audit.release_check import (
    decide_release,
    fetch_json,
    with_release_evidence,
)
from dependency_audit.version_ranges import osv_range

LOCK_FILE = "uv.lock"
ECOSYSTEM = Ecosystem.PYTHON


def parse_pip_audit(source: str | subprocess.CompletedProcess[str]) -> list[Advisory]:
    data = parse_json(source, "pip-audit")
    results: list[Advisory] = []
    for dependency in data.get("dependencies", []):
        for vulnerability in dependency.get("vulns", []):
            summary = " ".join(vulnerability.get("description", "").split())[:200]
            advisory_id = vulnerability["id"]
            fixes = vulnerability.get("fix_versions", [])
            results.append(Advisory(
                ecosystem=ECOSYSTEM,
                package=dependency["name"],
                installed=dependency.get("version"),
                fixed=fixes[0] if fixes else None,
                id=advisory_id,
                summary=summary,
                url=f"https://osv.dev/vulnerability/{advisory_id}",
            ))
    return results


def parse_uv_tree(text: str) -> list[OutdatedPackage]:
    results: list[OutdatedPackage] = []
    for line in text.splitlines()[1:]:
        match = re.search(r"([\w.-]+) v([^\s()]+).*?\(latest: v([^\s)]+)\)", line)
        if match:
            results.append(OutdatedPackage(ECOSYSTEM, match[1], match[2], match[3]))
    return results


def audit(checkout: Path, report: AuditReport) -> None:
    """Run advisory and outdated checks independently."""
    try:
        uv = resolve_tool("uv")
        uvx = resolve_tool("uvx")
        with tempfile.TemporaryDirectory(prefix="cli-code-audit-") as directory:
            requirements = Path(directory) / "requirements.txt"
            run_tool([uv, "export", "--frozen", "--no-hashes", "--no-emit-project",
                      "--format", "requirements-txt", "-o", str(requirements)], checkout)
            result = run_tool_result([uvx, "pip-audit", "-r", str(requirements), "--no-deps",
                                      "--disable-pip", "--format", "json", "--progress-spinner", "off"],
                                     checkout, accepted=(0, 1))
            report.advisories.extend(parse_pip_audit(result))
            advisories = report.advisories[:]

            @cache
            def release(package: str, installed: str, advisory_id: str):
                query = fetch_json("https://api.osv.dev/v1/query", {"package": {"name": package, "ecosystem": "PyPI"}, "version": installed})
                if not isinstance(query, dict) or query.get("next_page_token"):
                    raise AuditToolError("OSV query returned invalid or incomplete data")
                records = [item for item in query.get("vulns", []) if advisory_id == item.get("id") or advisory_id in item.get("aliases", [])]
                if not records:
                    raise AuditToolError(f"OSV has no matching record for {advisory_id}")
                ranges = [osv_range(item.get("affected", []), package, lambda value: Version(value)) for item in records]
                index = fetch_json(f"https://pypi.org/simple/{quote(canonicalize_name(package), safe='')}/", accept="application/vnd.pypi.simple.v1+json")
                published = {}
                for item in index.get("files", []):
                    if item.get("yanked"):
                        continue
                    name = item.get("filename", "")
                    try:
                        version = parse_wheel_filename(name)[1] if name.endswith(".whl") else parse_sdist_filename(name)[1]
                    except (ValueError, TypeError):
                        continue
                    if not version.is_prerelease and not version.is_devrelease:
                        published[str(version)] = version
                return decide_release(Version(installed), published, ranges)

            report.advisories = with_release_evidence(advisories, lambda item: release(item.package, item.installed or "", item.id))
    except (AuditToolError, KeyError, ValueError) as error:
        report.errors.append(StackError(ECOSYSTEM, str(error)))
    try:
        uv = resolve_tool("uv")
        output = run_tool([uv, "tree", "--outdated", "--depth", "1", "--frozen"], checkout)
        report.outdated.extend(parse_uv_tree(output))
    except (AuditToolError, KeyError, ValueError) as error:
        report.errors.append(StackError(ECOSYSTEM, str(error)))
