#!/usr/bin/env python3
"""End-to-end smoke test for the wiki's typed JSON API.

Starts `forge serve` with the mock provider in a temporary directory, waits for
readiness, then checks all six endpoints: status codes, JSON field names and
types, empty/missing inputs, and seeded/generated page storage. Exits non-zero
on the first failure and always stops the server and removes temporary state.
"""

from __future__ import annotations

import sys
import tempfile
import urllib.parse
from pathlib import Path

from api_check import (
    ROOT,
    expect,
    expect_list_str,
    expect_object,
    expect_status,
    report_failure,
    resolve_forge,
    serve,
)

def check_wiki(base: str, seeded_pages: int) -> None:
    query = lambda path, params: f"{base}{path}?{urllib.parse.urlencode(params)}"

    # /pages — seeded summaries, sorted by slug, count matches list length.
    pages = expect_object(
        "GET /pages", expect_status(base + "/pages", 200),
        {"pages": list, "count": float, "status": str},
    )
    expect(pages["status"] == "ok", f"/pages status: {pages['status']!r}")
    expect(pages["count"] == seeded_pages, f"/pages count: expected {seeded_pages}, got {pages['count']}")
    expect(len(pages["pages"]) == pages["count"], "/pages count does not match pages length")
    slugs = []
    for index, page in enumerate(pages["pages"]):
        summary = expect_object(f"/pages.pages[{index}]", page, {"slug": str, "title": str})
        expect(bool(summary["slug"]), f"/pages.pages[{index}] has empty slug")
        expect(bool(summary["title"]), f"/pages.pages[{index}] has empty title")
        slugs.append(summary["slug"])
    expect(slugs == sorted(slugs), f"/pages not sorted by slug: {slugs}")
    expect({"home", "getting-started", "task", "schedules"} <= set(slugs), "/pages missing seeded slugs")

    # /page — success, 404, and 400 responses.
    page_fields = {"slug": str, "title": str, "content": str, "status": str}
    home = expect_object("GET /page?slug=home", expect_status(query("/page", {"slug": "home"}), 200), page_fields)
    expect(home["status"] == "ok" and home["slug"] == "home", f"/page home: {home['status']!r}")
    expect(home["title"] == "FORGE", f"/page home title: {home['title']!r}")
    expect("# " in home["content"], "/page home has no Markdown content")
    missing = expect_object("GET /page?slug=missing", expect_status(query("/page", {"slug": "missing"}), 404), page_fields)
    expect(missing["status"] == "not_found", f"/page missing status: {missing['status']!r}")
    empty_page = expect_object("GET /page?slug=", expect_status(query("/page", {"slug": ""}), 400), page_fields)
    expect(empty_page["status"] == "missing_slug", f"/page empty status: {empty_page['status']!r}")

    # /search — mock success and empty-query error.
    search_fields = {"query": str, "results": str, "confidence": str, "status": str}
    found = expect_object("GET /search?q=task", expect_status(query("/search", {"q": "task"}), 200), search_fields)
    expect(found["status"] == "ok" and found["query"] == "task", f"/search ok: {found['status']!r}")
    expect(found["confidence"] in ("sure", "unsure"), f"/search confidence: {found['confidence']!r}")
    expect(bool(found["results"]), "/search returned empty results")
    empty_search = expect_object("GET /search?q=", expect_status(query("/search", {"q": ""}), 400), search_fields)
    expect(empty_search["status"] == "empty_query", f"/search empty status: {empty_search['status']!r}")
    expect(empty_search["confidence"] == "unknown", f"/search empty confidence: {empty_search['confidence']!r}")

    # /ask — mock success; the mock answer links no page, so sources is empty.
    ask_fields = {"question": str, "answer": str, "confidence": str, "sources": list, "status": str}
    answer = expect_object(
        "GET /ask?question=What is a task?",
        expect_status(query("/ask", {"question": "What is a task?"}), 200), ask_fields,
    )
    expect(answer["status"] == "ok", f"/ask ok status: {answer['status']!r}")
    expect(answer["confidence"] in ("sure", "unsure"), f"/ask confidence: {answer['confidence']!r}")
    expect(bool(answer["answer"]), "/ask returned empty answer")
    sources = expect_list_str("/ask.sources", answer["sources"])
    expect(sources == [], f"/ask mock answer cites no page, got sources: {sources!r}")
    expect(set(sources) <= set(slugs), f"/ask sources contain unknown slugs: {set(sources) - set(slugs)}")
    empty_ask = expect_object("GET /ask?question=", expect_status(query("/ask", {"question": ""}), 400), ask_fields)
    expect(empty_ask["status"] == "empty_question", f"/ask empty status: {empty_ask['status']!r}")
    expect(empty_ask["sources"] == [], "/ask empty should have no sources")

    # /fact_check — report for a page, 404, and 400 responses.
    fact_fields = {"slug": str, "report": str, "status": str}
    report = expect_object(
        "GET /fact_check?slug=home", expect_status(query("/fact_check", {"slug": "home"}), 200), fact_fields,
    )
    expect(report["status"] == "ok" and report["slug"] == "home", f"/fact_check ok: {report['status']!r}")
    expect("# Fact-Check Report" in report["report"], "/fact_check report missing header")
    fact_missing = expect_object(
        "GET /fact_check?slug=missing",
        expect_status(query("/fact_check", {"slug": "missing"}), 404), fact_fields,
    )
    expect(fact_missing["status"] == "not_found", f"/fact_check missing status: {fact_missing['status']!r}")
    fact_empty = expect_object(
        "GET /fact_check?slug=", expect_status(query("/fact_check", {"slug": ""}), 400), fact_fields,
    )
    expect(fact_empty["status"] == "missing_slug", f"/fact_check empty status: {fact_empty['status']!r}")

    # /generate — mock confidence is sure, so both generated pages are stored.
    generated = expect_object(
        "GET /generate", expect_status(base + "/generate", 200),
        {"result": str, "pages": list, "confidence": str, "status": str},
    )
    expect(generated["status"] == "ok", f"/generate status: {generated['status']!r}")
    expect(generated["confidence"] in ("sure", "unsure"),
           f"/generate confidence: {generated['confidence']!r}")
    expect(bool(generated["result"]), "/generate returned empty result")
    expect(generated["pages"] == ["auto-reference", "fact-check-report"],
           f"/generate pages: {generated['pages']!r}")

    after = expect_object(
        "GET /pages after /generate", expect_status(base + "/pages", 200),
        {"pages": list, "count": float, "status": str},
    )
    expect(after["status"] == "ok", f"/pages after generate status: {after['status']!r}")
    expected_count = seeded_pages + len(generated["pages"])
    expect(after["count"] == expected_count,
           f"/pages count after /generate: expected {expected_count}, got {after['count']}")
    expect(len(after["pages"]) == after["count"], "/pages after generate count mismatch")
    after_slugs = [page.get("slug") for page in after["pages"] if isinstance(page, dict)]
    expect(after_slugs == sorted(after_slugs), "/pages after generate is not sorted")
    expect({"auto-reference", "fact-check-report"} <= set(after_slugs),
           f"/pages after generate missing generated slugs: {after_slugs}")
    generated_page = expect_object(
        "GET /page?slug=auto-reference",
        expect_status(query("/page", {"slug": "auto-reference"}), 200), page_fields,
    )
    expect(generated_page["status"] == "ok" and bool(generated_page["content"]),
           "/page auto-reference was not stored")
    report_page = expect_object(
        "GET /page?slug=fact-check-report",
        expect_status(query("/page", {"slug": "fact-check-report"}), 200), page_fields,
    )
    expect(report_page["status"] == "ok" and "# Fact-Check Report" in report_page["content"],
           "/page fact-check-report was not stored")

def main() -> int:
    forge = resolve_forge()
    server = (ROOT / "wiki" / "server.forge").resolve()
    shared = (ROOT / "wiki" / "shared.forge").resolve()
    config = (ROOT / "wiki" / "forge.config.toml").resolve()
    seeded_pages = len(list((ROOT / "wiki" / "content").rglob("*.md")))

    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wiki-api-", dir=cache) as temp:
        work = Path(temp)
        log_path = work / "serve.log"
        try:
            with serve(forge, server, shared, config, work, probe="/pages") as base:
                check_wiki(base, seeded_pages)
        except AssertionError as exc:
            report_failure(exc, log_path)
            return 1

    print(f"OK: wiki API check passed ({seeded_pages} seeded pages, "
          f"{seeded_pages + 2} after /generate, 6 endpoints)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
