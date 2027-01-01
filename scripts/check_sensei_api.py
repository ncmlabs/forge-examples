#!/usr/bin/env python3
"""End-to-end smoke test for the forge-sensei typed JSON API.

Starts `forge serve` with the mock provider in a temporary HOME/cwd, then
checks every endpoint and webhook: status codes, JSON field names and types,
validation errors, honest wording, external mastery updates, batch/self
assessment, and the asynchronously stored knowledge entry. Exits non-zero on
the first failure and always stops the server and removes temporary state.
"""

from __future__ import annotations

import json
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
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

FACT = (
    "mock response gizmo predict check task greet with needs and gives clause "
    "flow pipeline with stages agent bot with start handler pure add function "
    "signature warden guard with manages list parse_ok"
)


def call(
    base: str,
    method: str,
    path: str,
    data: str | bytes | None = None,
    content_type: str | None = None,
    expect_status_code: int | None = None,
) -> tuple[int, str, str, object]:
    url = base + path
    body = data.encode() if isinstance(data, str) else data
    headers = {}
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = response.status
            ctype = response.headers.get("Content-Type", "")
            raw = response.read().decode()
    except urllib.error.HTTPError as exc:
        status = exc.code
        ctype = exc.headers.get("Content-Type", "")
        raw = exc.read().decode()
    except (urllib.error.URLError, OSError) as exc:
        raise AssertionError(f"{method} {url} failed: {exc}") from exc
    if expect_status_code is not None:
        expect(status == expect_status_code,
               f"{method} {path}: expected HTTP {expect_status_code}, got {status}: {raw[:200]}")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    return status, ctype, raw, parsed


def post_form(base: str, path: str, fields: dict[str, str], expected: int = 200) -> dict:
    payload = urllib.parse.urlencode(fields)
    _, _, raw, data = call(base, "POST", path, payload,
                           "application/x-www-form-urlencoded", expected)
    expect(isinstance(data, dict), f"POST {path}: expected JSON object, got {raw[:200]!r}")
    return data


def get_json(base: str, path: str, expected: int = 200) -> dict:
    _, _, raw, data = call(base, "GET", path, expect_status_code=expected)
    expect(isinstance(data, dict), f"GET {path}: expected JSON object, got {raw[:200]!r}")
    return data


def post_json(base: str, path: str, payload: object, expected: int = 200) -> dict:
    _, _, raw, data = call(base, "POST", path, json.dumps(payload),
                           "application/json", expected)
    expect(isinstance(data, dict), f"POST {path}: expected JSON object, got {raw[:200]!r}")
    return data


def check_sensei(base: str, work: Path) -> None:
    query_fields = {"answer": str, "confidence_tier": str, "sources_used": float}
    text_fields = {"result": str}
    assessment_fields = {
        "passed": bool, "prediction": str, "expected": str,
        "gap_topic": str, "status": str, "confidence_tier": str,
    }

    status = get_json(base, "/api/status")
    expect_object("status", status, {"status": str})
    expect(status["status"] == "forge-sensei | Level: novice | Mastery: 0% | Interactions: 0",
           f"unexpected initial status: {status['status']!r}")

    # Ingest a fact; the agent absorbs it asynchronously into ~/.forge/sensei.
    accepted = post_form(base, "/api/ingest-fact", {"category": "SYNTAX", "fact": FACT})
    expect_object("ingest-fact", accepted, text_fields)
    expect(accepted["result"] == "Accepted fact [SYNTAX]", f"ingest-fact wording: {accepted!r}")
    empty = post_form(base, "/api/ingest-fact", {"category": "", "fact": "x"}, expected=400)
    expect_object("ingest-fact empty", empty, text_fields)
    knowledge_file = work / "home" / ".forge" / "sensei" / "knowledge.json"
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if knowledge_file.is_file() and "gizmo predict check" in knowledge_file.read_text(encoding="utf-8"):
            break
        time.sleep(0.2)
    expect(knowledge_file.is_file() and "gizmo predict check" in knowledge_file.read_text(encoding="utf-8"),
           f"fact was not stored asynchronously in {knowledge_file}")

    # Ask: form-encoded, JSON responses, special characters, empty validation.
    ask_question = "What is gizmo predict check & + % FORGE?"
    asked = post_form(base, "/api/ask", {"question": ask_question})
    expect_object("ask", asked, query_fields)
    expect(asked["answer"] == "mock response" and asked["confidence_tier"] == "sure",
           f"ask result: {asked!r}")
    expect(asked["sources_used"] == 1, f"ask sources_used: {asked!r}")
    empty_question = post_form(base, "/api/ask", {"question": ""}, expected=400)
    expect_object("ask empty", empty_question, query_fields)
    expect(empty_question["confidence_tier"] == "unknown", f"ask empty tier: {empty_question!r}")
    get_asked = get_json(base, "/api/ask?question=" + urllib.parse.quote(ask_question))
    expect_object("ask GET", get_asked, query_fields)
    expect(get_asked["answer"] == "mock response", f"ask GET result: {get_asked!r}")
    expect_status(base + "/api/ask?question=", 400)

    # Review.
    reviewed = post_form(base, "/api/review", {"code": "pure bad\n  do\n    give 1"})
    expect_object("review", reviewed, text_fields)
    expect(reviewed["result"] == "mock response", f"review result: {reviewed!r}")
    empty_review = post_form(base, "/api/review", {"code": ""}, expected=400)
    expect_object("review empty", empty_review, text_fields)
    expect(empty_review["result"] == "No code was provided to review.",
           f"review empty wording: {empty_review!r}")

    # Ingest validates empty paths; document ingest happens after assessments.
    empty_ingest = post_form(base, "/api/ingest", {"document_path": ""}, expected=400)
    expect_object("ingest empty", empty_ingest, text_fields)
    expect(empty_ingest["result"] == "A document path is required.", f"ingest empty: {empty_ingest!r}")

    # Detailed assessment: made, unavailable/invalid wording, and tiers.
    detail = get_json(base, "/api/assess-detailed?test_input="
                      + urllib.parse.quote("gizmo predict check")
                      + "&expected=" + urllib.parse.quote("mock response"))
    expect_object("assess-detailed", detail, assessment_fields)
    expect(detail["status"] == "ok" and detail["passed"] is True,
           f"assess-detailed result: {detail!r}")
    expect(detail["confidence_tier"] == "sure" and detail["prediction"] == "mock response",
           f"assess-detailed confidence: {detail!r}")
    invalid_detail = get_json(base, "/api/assess-detailed?test_input=&expected=x", expected=400)
    expect_object("assess-detailed invalid", invalid_detail, assessment_fields)
    expect(invalid_detail["status"] == "invalid", f"assess-detailed invalid: {invalid_detail!r}")

    # Self-assess before competing entries exist: all 5 made, all failed in mock.
    self_assessed = post_json(base, "/api/self-assess", {})
    expect_object("self-assess", self_assessed, text_fields)
    expect("Self-assessment complete: 0/5 assessments passed (0%); 0 not assessed, level novice."
           in self_assessed["result"], f"self-assess wording: {self_assessed['result']!r}")

    # Batch assessment JSON arrays, mismatch validation, mastery update.
    batch = post_json(base, "/api/batch-assess", {
        "tests": ["gizmo predict check", "gizmo"],
        "expectations": ["mock response", "mock response"],
    })
    expect_object("batch-assess", batch, assessment_fields)
    expect(batch["status"] == "ok" and batch["passed"] is True
           and "2/2 assessments passed (100%)" in batch["prediction"],
           f"batch-assess result: {batch!r}")
    mismatch = post_json(base, "/api/batch-assess",
                         {"tests": ["a"], "expectations": []}, expected=400)
    expect_object("batch-assess mismatch", mismatch, assessment_fields)
    expect(mismatch["status"] == "invalid", f"batch-assess mismatch: {mismatch!r}")
    empty_batch = post_json(base, "/api/batch-assess",
                            {"tests": [], "expectations": []}, expected=400)
    expect(empty_batch["status"] == "invalid", f"batch-assess empty: {empty_batch!r}")

    mastery = post_form(base, "/api/update-mastery", {"score": "55"})
    expect_object("update-mastery", mastery, text_fields)
    expect(mastery["result"] == "Mastery set to apprentice (55%) from the client-provided value.",
           f"update-mastery wording: {mastery!r}")
    for bad in ("101", "-1"):
        rejected = post_form(base, "/api/update-mastery", {"score": bad}, expected=400)
        expect_object("update-mastery invalid", rejected, text_fields)
        expect(rejected["result"] == "Mastery score must be between 0 and 100.",
               f"update-mastery invalid: {rejected!r}")
    updated_status = get_json(base, "/api/status")
    expect("Level: apprentice | Mastery: 55%" in updated_status["status"],
           f"status after external mastery: {updated_status!r}")

    # Deep dive is honest about not spawning over HTTP.
    deep = post_form(base, "/api/deep-dive", {"topic": "SYNTAX"})
    expect_object("deep-dive", deep, text_fields)
    expect("No specialist was spawned for [SYNTAX]" in deep["result"],
           f"deep-dive wording: {deep!r}")
    empty_deep = post_form(base, "/api/deep-dive", {"topic": ""}, expected=400)
    expect_object("deep-dive empty", empty_deep, text_fields)

    # Session learning validates input and preserves confidence wording.
    learned = post_form(base, "/api/learn-from-session",
                        {"question": "How?", "resolution": "Do it"})
    expect_object("learn-from-session", learned, text_fields)
    expect(learned["result"] == "Accepted session lesson (confidence: sure)",
           f"learn-from-session wording: {learned!r}")
    empty_learn = post_form(base, "/api/learn-from-session",
                            {"question": "", "resolution": "x"}, expected=400)
    expect_object("learn-from-session empty", empty_learn, text_fields)

    # Webhooks: JSON content type, validation, and accepted wording.
    _, ctype, raw, _ = call(base, "POST", "/webhook/webhook_ingest",
                            json.dumps({"category": "SYNTAX", "fact": "webhook fact"}),
                            "application/json")
    expect("text/plain" in ctype, f"webhook content type: {ctype!r}")
    expect(raw == "accepted: fact queued for learning", f"webhook ingest body: {raw!r}")
    _, _, raw, _ = call(base, "POST", "/webhook/webhook_learn",
                        json.dumps({"question": "q", "resolution": "r"}),
                        "application/json")
    expect(raw == "accepted: session lesson queued for learning (confidence: sure)",
           f"webhook learn body: {raw!r}")
    _, _, raw, _ = call(base, "POST", "/webhook/webhook_ingest", "x=1",
                        "application/x-www-form-urlencoded", 400)
    expect("Content-Type must be application/json" in raw, f"webhook non-JSON body: {raw!r}")

    # Valid document ingest at the end (its handler learns asynchronously).
    doc = work / "doc.md"
    doc.write_text("# Sensei fixture\nA queued document.\n", encoding="utf-8")
    ingested = post_form(base, "/api/ingest", {"document_path": str(doc)})
    expect_object("ingest", ingested, text_fields)
    expect(ingested["result"] == f"Accepted ingest request: {doc}",
           f"ingest wording: {ingested!r}")


def main() -> int:
    forge = resolve_forge()
    server = ROOT / "forge-sensei" / "server" / "web.forge"
    config = ROOT / "forge-sensei" / "server" / "forge.config.toml"
    shared = [
        ROOT / "forge-sensei" / "shared" / "types.forge",
        ROOT / "forge-sensei" / "shared" / "events.forge",
        ROOT / "forge-sensei" / "shared" / "states.forge",
        ROOT / "forge-sensei" / "server" / "tasks.forge",
        ROOT / "forge-sensei" / "server" / "flows.forge",
        ROOT / "forge-sensei" / "server" / "agent.forge",
    ]
    cache = ROOT / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sensei-api-", dir=cache) as temp:
        work = Path(temp)
        log_path = work / "serve.log"
        try:
            with serve(
                forge, server, shared, config, work, probe="/api/status",
                ready=lambda data: str(data.get("status", "")).startswith("forge-sensei | Level:"),
            ) as base:
                check_sensei(base, work)
        except AssertionError as exc:
            report_failure(exc, log_path)
            return 1

    print("OK: sensei API check passed (11 endpoints, 2 webhooks, async knowledge)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
