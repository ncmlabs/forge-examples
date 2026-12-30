#!/usr/bin/env python3
"""End-to-end smoke test for the wiki's typed JSON API.

Starts `forge serve` with the mock provider in a temporary directory, waits for
readiness, then checks all six endpoints: status codes, JSON field names and
types, empty/missing inputs, and seeded/generated page storage. Exits non-zero
on the first failure and always stops the server and removes temporary state.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def forge_binary() -> str:
    forge = os.environ.get("FORGE")
    if not forge:
        sys.exit("FORGE is not set (path to the forge binary, e.g. FORGE=/path/to/forge)")
    return forge

def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

def get_json(url: str, timeout: float = 20.0) -> tuple[int, object]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, body = exc.code, exc.read()
    except (urllib.error.URLError, OSError) as exc:
        raise AssertionError(f"GET {url} failed: {exc}") from exc
    try:
        return status, json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AssertionError(f"GET {url} returned invalid JSON: {body[:200]!r}") from exc

def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)

def expect_object(label: str, value: object, fields: dict[str, type]) -> dict:
    expect(isinstance(value, dict), f"{label}: expected JSON object, got {type(value).__name__}")
    for key, expected_type in fields.items():
        expect(key in value, f"{label}: missing field {key!r}")
        actual = value[key]
        if expected_type is float:
            # FORGE's Number serializes as a JSON float; bool is not a number.
            ok = isinstance(actual, (int, float)) and not isinstance(actual, bool)
        else:
            ok = isinstance(actual, expected_type)
        expect(ok, f"{label}.{key}: expected {expected_type}, got {actual!r}")
    return value

def expect_status(url: str, status: int) -> dict:
    actual, data = get_json(url)
    expect(actual == status, f"{url}: expected HTTP {status}, got {actual}")
    expect(isinstance(data, dict), f"{url}: response is not a JSON object")
    return data

def expect_list_str(label: str, value: object) -> list[str]:
    expect(isinstance(value, list), f"{label}: expected list, got {type(value).__name__}")
    expect(all(isinstance(item, str) for item in value), f"{label}: expected list of strings")
    return value

def wait_ready(base: str, proc: subprocess.Popen, log_path: Path, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    last_error = "no response"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            raise AssertionError(f"forge serve exited early (code {proc.returncode}):\n{log}")
        try:
            status, data = get_json(base + "/pages", timeout=2.0)
            if status == 200 and isinstance(data, dict) and data.get("status") == "ok":
                return
            last_error = f"HTTP {status}: {data!r}"
        except AssertionError as exc:
            last_error = str(exc)
        time.sleep(0.25)
    log = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
    raise AssertionError(f"server did not become ready in {timeout}s ({last_error}):\n{log}")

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
    forge_path = Path(forge_binary()).expanduser()
    forge = str((forge_path if forge_path.is_absolute() else Path.cwd() / forge_path).resolve())
    server = (ROOT / "wiki" / "server.forge").resolve()
    shared = (ROOT / "wiki" / "shared.forge").resolve()
    config = (ROOT / "wiki" / "forge.config.toml").resolve()
    seeded_pages = len(list((ROOT / "wiki" / "content").rglob("*.md")))

    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wiki-api-", dir=cache) as temp:
        work = Path(temp)
        (work / "home").mkdir()
        (work / "tmp").mkdir()
        log_path = work / "serve.log"
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        env = {
            "HOME": str(work / "home"),
            "PATH": "/usr/bin:/bin",
            "TMPDIR": str(work / "tmp"),
            "FORGE_MOCK": "1",
            "FORGE_CONFIG": str(config),
        }
        with log_path.open("wb") as log:
            proc = subprocess.Popen(
                [forge, "serve", "--port", str(port), "--host", "127.0.0.1",
                 str(server), "-s", str(shared)],
                cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                wait_ready(base, proc, log_path)
                check_wiki(base, seeded_pages)
            except AssertionError as exc:
                print(f"FAIL: {exc}", file=sys.stderr)
                if proc.poll() is None:
                    log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
                    if log_tail.strip():
                        print("--- forge serve log ---", file=sys.stderr)
                        print(log_tail, file=sys.stderr)
                return 1
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)

    print(f"OK: wiki API check passed ({seeded_pages} seeded pages, "
          f"{seeded_pages + 2} after /generate, 6 endpoints)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
