#!/usr/bin/env python3
"""End-to-end smoke test for the sentinel's typed JSON API.

Creates a small git repository (11 commits on `development`, one unmerged
branch, `src/main.rs` with 4 lines), starts `forge serve` there with the mock
provider, and checks all four endpoints: status codes, JSON field names and
types, unavailable states, scan results, and the asynchronously stored analyst
insight. Exits non-zero on the first failure and always stops the server and
removes temporary state.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from api_check import (
    ROOT,
    expect,
    expect_object,
    expect_status,
    report_failure,
    resolve_forge,
    serve,
)


def run_git(work: Path, *args: str) -> None:
    proc = subprocess.run(["git", *args], cwd=work, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")


def make_repo(work: Path) -> None:
    run_git(work, "init", "-q", "-b", "development")
    run_git(work, "config", "user.email", "sentinel@example.com")
    run_git(work, "config", "user.name", "Sentinel Test")
    run_git(work, "config", "commit.gpgsign", "false")
    src = work / "src"
    src.mkdir()
    (src / "main.rs").write_text(
        "fn main() {\n    // sentinel fixture\n    println!(\"sentinel\");\n}\n",
        encoding="utf-8",
    )
    notes = work / "NOTES.md"
    notes.write_text("# Sentinel fixture notes\n", encoding="utf-8")
    run_git(work, "add", "-A")
    run_git(work, "commit", "-q", "-m", "Initial fixture")
    for number in range(2, 12):
        with notes.open("a", encoding="utf-8") as handle:
            handle.write(f"- change {number}\n")
        run_git(work, "add", "-A")
        run_git(work, "commit", "-q", "-m", f"Fixture commit {number}")
    run_git(work, "checkout", "-q", "-b", "feature/unmerged")
    (src / "feature.rs").write_text("pub fn feature() {}\n", encoding="utf-8")
    run_git(work, "add", "-A")
    run_git(work, "commit", "-q", "-m", "Unmerged feature")
    run_git(work, "checkout", "-q", "development")
    # serve resolves the configured skill_dirs relative to its working directory.
    shutil.copytree(ROOT / "sentinel" / "skills", work / "sentinel" / "skills")


def check_sentinel(base: str) -> None:
    metric_fields = {"value": str, "available": bool}
    health_fields = {"label": str, "confidence": str}
    insight_fields = {"text": str, "confidence": str, "available": bool}
    commit_fields = {"hash": str, "message": str, "author": str, "age": str}
    overview_fields = {
        "health": dict,
        "commits_this_week": dict,
        "unmerged_branches": dict,
        "codebase_size": dict,
        "latest_insight": dict,
        "status": str,
    }

    # /overview before a scan: stored health/insight are empty, git metrics are live.
    overview = expect_object(
        "GET /overview", expect_status(base + "/overview", 200), overview_fields,
    )
    expect(overview["status"] == "ok", f"/overview status: {overview['status']!r}")
    health = expect_object("/overview.health", overview["health"], health_fields)
    expect(health["label"] == "unknown" and health["confidence"] == "unknown",
           f"/overview health before scan: {health!r}")
    velocity = expect_object(
        "/overview.commits_this_week", overview["commits_this_week"], metric_fields,
    )
    expect(velocity["available"] is True and velocity["value"] == "11",
           f"/overview commits_this_week: {velocity!r}")
    branches = expect_object(
        "/overview.unmerged_branches", overview["unmerged_branches"], metric_fields,
    )
    expect(branches["available"] is True and branches["value"] == "1",
           f"/overview unmerged_branches: {branches!r}")
    size = expect_object("/overview.codebase_size", overview["codebase_size"], metric_fields)
    expect(size["available"] is True and size["value"] == "4",
           f"/overview codebase_size: {size!r}")
    before_insight = expect_object(
        "/overview.latest_insight", overview["latest_insight"], insight_fields,
    )
    expect(before_insight["available"] is False and before_insight["text"] == ""
           and before_insight["confidence"] == "unknown",
           f"/overview latest insight before scan: {before_insight!r}")

    # /recent_commits — newest first, bounded to 10 by the server task.
    recent = expect_object(
        "GET /recent_commits", expect_status(base + "/recent_commits", 200),
        {"commits": list, "available": bool, "status": str},
    )
    expect(recent["available"] is True and recent["status"] == "ok",
           f"/recent_commits: {recent!r}")
    expect(len(recent["commits"]) == 10, f"/recent_commits count: {len(recent['commits'])}")
    for index, commit in enumerate(recent["commits"]):
        parsed = expect_object(f"/recent_commits.commits[{index}]", commit, commit_fields)
        expect(bool(parsed["hash"]) and bool(parsed["message"])
               and parsed["author"] == "Sentinel Test" and bool(parsed["age"]),
               f"/recent_commits.commits[{index}] fields: {parsed!r}")
    expect(recent["commits"][0]["message"] == "Fixture commit 11",
           f"/recent_commits newest message: {recent['commits'][0]['message']!r}")

    # /insights before a scan — both slots are absent, not empty strings with a tier.
    empty_insights = expect_object(
        "GET /insights", expect_status(base + "/insights", 200),
        {"latest": dict, "analysis": dict, "status": str},
    )
    expect(empty_insights["status"] == "ok", f"/insights status: {empty_insights['status']!r}")
    for key in ("latest", "analysis"):
        value = expect_object(f"/insights.{key}", empty_insights[key], insight_fields)
        expect(value["available"] is False and value["text"] == ""
               and value["confidence"] == "unknown",
               f"/insights.{key} before scan: {value!r}")

    # /scan — synchronous flow result, normalized health, stored analysis.
    report = expect_object(
        "GET /scan", expect_status(base + "/scan", 200),
        {"result": str, "health": dict, "analysis": dict, "status": str},
    )
    expect(report["status"] == "ok", f"/scan status: {report['status']!r}")
    expect(report["result"].startswith("Scan complete"), f"/scan result: {report['result']!r}")
    scanned_health = expect_object("/scan.health", report["health"], health_fields)
    expect(scanned_health["label"] == "unknown" and scanned_health["confidence"] == "unknown",
           f"/scan health under mock provider: {scanned_health!r}")
    analysis = expect_object("/scan.analysis", report["analysis"], insight_fields)
    expect(analysis["available"] is True and bool(analysis["text"]),
           f"/scan analysis: {analysis!r}")
    expect(analysis["confidence"] in ("sure", "unsure"),
           f"/scan analysis confidence: {analysis['confidence']!r}")

    # Analyst insight arrives asynchronously after ScanComplete; poll /insights.
    deadline = time.monotonic() + 15.0
    got_insights = None
    while time.monotonic() < deadline:
        data = expect_object(
            "GET /insights", expect_status(base + "/insights", 200),
            {"latest": dict, "analysis": dict, "status": str},
        )
        if expect_object("/insights.latest", data["latest"], insight_fields)["available"] is True:
            got_insights = data
            break
        time.sleep(0.25)
    expect(got_insights is not None, "/insights latest was not stored after /scan")
    latest_insight = expect_object("/insights.latest", got_insights["latest"], insight_fields)
    expect(bool(latest_insight["text"]), "/insights latest text is empty")
    expect(latest_insight["confidence"] in ("sure", "unsure"),
           f"/insights latest confidence: {latest_insight['confidence']!r}")
    stored_analysis = expect_object("/insights.analysis", got_insights["analysis"], insight_fields)
    expect(stored_analysis["available"] is True
           and stored_analysis["text"] == analysis["text"]
           and stored_analysis["confidence"] == analysis["confidence"],
           f"/insights analysis mismatch: {stored_analysis!r}")

    # /overview after scan reflects the stored health and latest insight.
    after = expect_object(
        "GET /overview after scan", expect_status(base + "/overview", 200), overview_fields,
    )
    after_health = expect_object("/overview.health after scan", after["health"], health_fields)
    expect(after_health == scanned_health,
           f"/overview health after scan: {after_health!r}")
    after_insight = expect_object(
        "/overview.latest_insight after scan", after["latest_insight"], insight_fields,
    )
    expect(after_insight["available"] is True
           and after_insight["text"] == latest_insight["text"]
           and after_insight["confidence"] == latest_insight["confidence"],
           f"/overview latest insight after scan: {after_insight!r}")


def main() -> int:
    forge = resolve_forge()
    server = (ROOT / "sentinel" / "server.forge").resolve()
    shared = (ROOT / "sentinel" / "shared.forge").resolve()
    config = (ROOT / "sentinel" / "forge.config.toml").resolve()

    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sentinel-api-", dir=cache) as temp:
        work = Path(temp)
        log_path = work / "serve.log"
        try:
            make_repo(work)
            with serve(forge, server, shared, config, work, probe="/overview") as base:
                check_sentinel(base)
        except AssertionError as exc:
            report_failure(exc, log_path)
            return 1

    print("OK: sentinel API check passed (4 endpoints, small git repository)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
