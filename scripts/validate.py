#!/usr/bin/env python3
"""Validate the FORGE showcase examples in this repo against a FORGE binary.

The validator reads `validation.toml` and drives the FORGE CLI:

  * `check = "ok"`      -> `forge check --json` must report no errors. Warnings
                           are allowed for check-only cases and counted.
  * `check = "error"`   -> errors must be reported and every `expect` entry must
                           match an error diagnostic's code or message.
  * `merge = true`      -> one check composes the listed files; non-merge cases
                           are checked file by file. Cases with `manifest` pass
                           `--manifest` to `forge check` (and `forge run`).
  * `config = "..."`    -> passed to FORGE as `FORGE_CONFIG`.
  * `run = "mock"`      -> `FORGE_MOCK=1 forge run --json` in a clean working
                           directory; output is compared with
                           `expected/<case name>.txt`. A mock case must be
                           warning-free. `run_error` expects a runtime failure
                           containing the given text.
  * `run = "live_only"` -> skipped (needs external agents, providers or side
                           effects).
  * `build = true`      -> `forge build --dry-run --json` (validation and kind
                           detection, no Rust compilation).
  * `broken = "..."`    -> checked as usual, reported as BROKEN, and fails the
                           run if the check unexpectedly passes.

Every `*.forge` file in the working tree (tracked or new, excluding paths with a
`static` component, matching the FORGE example discovery rule) must appear in a
case's `paths` or in a manifest's `[build]` entry/sources.

The FORGE binary is taken from the `FORGE` environment variable.

Usage: FORGE=./forge python3 scripts/validate.py
"""

from __future__ import annotations

import json
import os
import posixpath
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CHECK_TIMEOUT_SECS = 120
RUN_TIMEOUT_SECS = 120
BUILD_TIMEOUT_SECS = 120

KNOWN_FIELDS = {
    "name",
    "paths",
    "check",
    "expect",
    "merge",
    "manifest",
    "config",
    "run",
    "reason",
    "build",
    "broken",
    "run_error",
}
RUN_MODES = {None, "mock", "live_only"}


class ValidationError(Exception):
    """Invalid manifest, manifest project, or repository layout."""


def forge_binary() -> str:
    forge = os.environ.get("FORGE")
    if not forge:
        sys.exit("FORGE is not set (path to the forge binary, e.g. FORGE=./forge)")
    return forge


# ── Manifest and coverage ──────────────────────────────────────


def load_cases(root: Path) -> list[dict[str, Any]]:
    manifest_path = root / "validation.toml"
    try:
        document = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValidationError(f"cannot read {manifest_path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ValidationError(f"invalid {manifest_path}: {exc}") from exc

    cases = document.get("cases")
    if not isinstance(cases, list):
        raise ValidationError("validation.toml must contain a [[cases]] array")

    seen: set[str] = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ValidationError(f"case #{index + 1} is not a table")
        if "pending" in case:
            raise ValidationError(
                f"case {case.get('name', index + 1)!r}: `pending` is no longer "
                "supported; fix the example or mark it `broken` with a reason"
            )
        unknown = sorted(set(case) - KNOWN_FIELDS)
        if unknown:
            raise ValidationError(
                f"case {case.get('name', index + 1)!r}: unknown field(s): {', '.join(unknown)}"
            )

        name = case.get("name")
        if not isinstance(name, str) or not name:
            raise ValidationError(f"case #{index + 1} needs a non-empty `name`")
        if name in seen:
            raise ValidationError(f"duplicate case name: {name!r}")
        seen.add(name)

        paths = case.get("paths")
        if not isinstance(paths, list) or not paths or not all(
            isinstance(path, str) and path for path in paths
        ):
            raise ValidationError(f"case {name!r} needs a non-empty `paths` list of strings")
        if case.get("check") not in ("ok", "error"):
            raise ValidationError(f"case {name!r} has invalid `check` (expected ok or error)")
        if case.get("run") not in RUN_MODES:
            raise ValidationError(
                f"case {name!r} has invalid `run` (expected mock, live_only, or omitted)"
            )
        for field in ("manifest", "config", "reason", "broken", "run_error"):
            if field in case and not isinstance(case[field], str):
                raise ValidationError(f"case {name!r} field `{field}` must be a string")
        for field in ("merge", "build"):
            if field in case and not isinstance(case[field], bool):
                raise ValidationError(f"case {name!r} field `{field}` must be true or false")
        expect = case.get("expect", [])
        if not isinstance(expect, list) or not all(isinstance(item, str) for item in expect):
            raise ValidationError(f"case {name!r} field `expect` must be a list of strings")
        if case.get("run_error") is not None and case.get("run") != "mock":
            raise ValidationError(f"case {name!r} has `run_error` without `run = \"mock\"`")
        if case.get("run") == "mock" and case.get("broken"):
            raise ValidationError(f"case {name!r} cannot be both broken and run = \"mock\"")
        if case.get("broken"):
            allowed = {"wiki", "sentinel", "observer", "forge-sensei"}
            if not any(
                allowed.intersection(Path(path.replace("\\", "/")).parts)
                for path in paths
            ):
                raise ValidationError(
                    f"case {name!r}: broken is only allowed for wiki, sentinel, "
                    "observer, or forge-sensei showcases"
                )
            if case.get("build"):
                raise ValidationError(f"case {name!r} cannot be both broken and build = true")
        if case.get("run") == "mock" and not case.get("manifest") and len(paths) != 1:
            raise ValidationError(
                f"case {name!r} with run = \"mock\" needs one path or a manifest"
            )

    return cases


def _normalize_rel(path: str) -> str:
    return posixpath.normpath(path.replace("\\", "/"))


def _has_static_component(rel: str) -> bool:
    return "static" in Path(rel).parts


def tracked_forge_files(root: Path) -> list[str]:
    """Tracked and new .forge files, falling back to a walk outside git."""
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                "*.forge",
            ],
            capture_output=True,
            timeout=30,
        )
        if proc.returncode == 0:
            files = proc.stdout.decode("utf-8", "replace").split("\0")
            return sorted(
                path
                for path in files
                if path and not _has_static_component(path)
            )
    except (OSError, subprocess.SubprocessError):
        pass

    found: set[str] = set()
    skip_dirs = {".git", ".cache", "node_modules", "target"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in skip_dirs)
        for filename in filenames:
            if not filename.endswith(".forge"):
                continue
            rel = Path(dirpath, filename).relative_to(root).as_posix()
            if not _has_static_component(rel):
                found.add(rel)
    return sorted(found)


def manifest_project_sources(root: Path, manifest_rel: str) -> list[str]:
    manifest_path = root / manifest_rel
    try:
        document = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValidationError(f"cannot read manifest project {manifest_rel}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ValidationError(f"invalid manifest project {manifest_rel}: {exc}") from exc

    build = document.get("build", {})
    if not isinstance(build, dict):
        raise ValidationError(f"{manifest_rel}: [build] must be a table")
    rels: list[str] = []
    entry = build.get("entry")
    if entry is not None:
        if not isinstance(entry, str):
            raise ValidationError(f"{manifest_rel}: [build].entry must be a string")
        rels.append(entry)
    sources = build.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(item, str) for item in sources):
        raise ValidationError(f"{manifest_rel}: [build].sources must be a list of strings")
    rels.extend(sources)

    root_resolved = root.resolve()
    resolved: list[str] = []
    for rel in rels:
        target = (manifest_path.parent / rel).resolve()
        try:
            resolved.append(target.relative_to(root_resolved).as_posix())
        except ValueError:
            # A manifest may point outside the repo; such a file cannot cover a
            # tracked repo file, so omit it from coverage.
            continue
    return resolved


def uncovered_forge_files(root: Path, cases: list[dict[str, Any]]) -> list[str]:
    covered: set[str] = set()
    for case in cases:
        covered.update(_normalize_rel(path) for path in case["paths"])
        if case.get("manifest"):
            covered.update(manifest_project_sources(root, case["manifest"]))
    tracked = set(tracked_forge_files(root))
    return sorted(tracked - covered)


# ── FORGE invocations ─────────────────────────────────────────


def sanitized_env(
    root: Path,
    case: dict[str, Any],
    home: Path,
    tmpdir: Path,
    mock: bool = False,
) -> dict[str, str]:
    """A minimal environment: no user config, provider variables or API keys."""
    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
        "TMPDIR": str(tmpdir),
    }
    if case.get("config"):
        env["FORGE_CONFIG"] = str((root / case["config"]).resolve())
    if mock:
        env["FORGE_MOCK"] = "1"
    return env


def run_process(
    args: list[str],
    cwd: Path,
    env: dict[str, str],
    timeout: int,
) -> tuple[subprocess.CompletedProcess[str] | None, str | None]:
    try:
        return (
            subprocess.run(
                args,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            ),
            None,
        )
    except subprocess.TimeoutExpired:
        return None, f"timed out after {timeout}s: {' '.join(args)}"
    except OSError as exc:
        return None, f"could not run {args[0]}: {exc}"


def _parse_json_stdout(proc: subprocess.CompletedProcess[str], label: str) -> tuple[dict | None, str | None]:
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        tail = (proc.stderr or proc.stdout).strip().splitlines()
        last = tail[-1] if tail else "no output"
        return None, f"{label} exited {proc.returncode} without valid JSON: {exc} ({last})"
    if not isinstance(payload, dict):
        return None, f"{label} JSON output is not an object"
    return payload, None


def check_invocations(case: dict[str, Any]) -> list[list[str]]:
    paths = list(case["paths"])
    manifest = case.get("manifest")
    common = ["check", "--json"]
    if manifest:
        common += ["--manifest", manifest]
    if case.get("merge"):
        return [common + ["--merge"] + paths]
    return [common + [path] for path in paths]


def run_case_check(
    forge: str,
    root: Path,
    case: dict[str, Any],
    home: Path,
    tmpdir: Path,
) -> dict[str, Any]:
    outcome: dict[str, Any] = {
        "errors": [],
        "warnings": [],
        "diagnostics": [],
        "runtime_errors": [],
        "infrastructure": [],
    }
    env = sanitized_env(root, case, home, tmpdir)
    for invocation in check_invocations(case):
        proc, failure = run_process([forge, *invocation], root, env, CHECK_TIMEOUT_SECS)
        if failure or proc is None:
            outcome["infrastructure"].append(failure or "forge check failed to start")
            continue
        payload, parse_failure = _parse_json_stdout(proc, "forge check")
        if parse_failure or payload is None:
            outcome["infrastructure"].append(parse_failure or "forge check returned no JSON")
            continue

        data = payload.get("data")
        if not isinstance(data, dict):
            data = {}
        diagnostics = data.get("diagnostics", [])
        if not isinstance(diagnostics, list):
            outcome["infrastructure"].append("forge check JSON data.diagnostics is not a list")
            continue
        invocation_errors: list[dict] = []
        invocation_warnings: list[dict] = []
        invalid_diag = False
        for diag in diagnostics:
            if not isinstance(diag, dict):
                outcome["infrastructure"].append("forge check reported a non-object diagnostic")
                invalid_diag = True
                break
            severity = diag.get("severity")
            if severity == "error":
                invocation_errors.append(diag)
            elif severity == "warning":
                invocation_warnings.append(diag)
            else:
                outcome["infrastructure"].append(
                    f"forge check reported unknown diagnostic severity {severity!r}"
                )
                invalid_diag = True
                break
        if invalid_diag:
            continue
        outcome["errors"].extend(invocation_errors)
        outcome["warnings"].extend(invocation_warnings)
        outcome["diagnostics"].extend(diagnostics)

        status = payload.get("status")
        error_info = payload.get("error")
        error_message = (
            error_info.get("message") if isinstance(error_info, dict) else None
        )
        error_message = str(error_message) if error_message else None

        if proc.returncode == 0:
            if status != "success" or invocation_errors or invocation_warnings:
                outcome["infrastructure"].append(
                    "forge check exited 0 with "
                    f"status={status!r}, {len(invocation_errors)} error(s), "
                    f"{len(invocation_warnings)} warning(s)"
                )
        elif proc.returncode == 2:
            if status != "warning" or invocation_errors or not invocation_warnings:
                outcome["infrastructure"].append(
                    "forge check exited 2 with "
                    f"status={status!r}, {len(invocation_errors)} error(s), "
                    f"{len(invocation_warnings)} warning(s)"
                )
        elif proc.returncode == 1:
            if status != "error":
                outcome["infrastructure"].append(
                    f"forge check exited 1 with status={status!r}"
                )
            elif not invocation_errors:
                if error_message:
                    outcome["runtime_errors"].append(error_message)
                else:
                    outcome["infrastructure"].append(
                        "forge check exited 1 without diagnostics or an error message"
                    )
        else:
            outcome["infrastructure"].append(
                f"forge check exited with unexpected code {proc.returncode} "
                "(expected 0, 1, or 2)"
            )
    return outcome


def _warning_text(diag: dict[str, Any]) -> str:
    return f"{diag.get('code', '?')}: {diag.get('message', '')}"


def _error_text(diag: dict[str, Any]) -> str:
    return f"[{diag.get('code', '?')}] {diag.get('message', '')}"


def ok_check_failure(outcome: dict[str, Any]) -> str | None:
    if outcome["infrastructure"]:
        return outcome["infrastructure"][0]
    if outcome["errors"]:
        return "unexpected checker error: " + _error_text(outcome["errors"][0])
    if outcome["runtime_errors"]:
        return f"unexpected check failure: {outcome['runtime_errors'][0]}"
    return None


def expected_error_failure(case: dict[str, Any], outcome: dict[str, Any]) -> str | None:
    if outcome["infrastructure"]:
        return outcome["infrastructure"][0]
    if not outcome["errors"]:
        if outcome["runtime_errors"]:
            return (
                "expected checker errors but check failed at runtime: "
                f"{outcome['runtime_errors'][0]}"
            )
        return "expected checker errors but none were reported"

    errors = outcome["errors"]
    missing: list[str] = []
    for expected in case.get("expect", []):
        matched = any(
            str(diag.get("code")) == expected
            or expected in str(diag.get("message", ""))
            for diag in errors
        )
        if not matched:
            missing.append(expected)
    if missing:
        reported = "; ".join(_error_text(diag) for diag in errors[:3])
        return f"missing expected diagnostic(s) {missing}; reported: {reported}"
    return None


def expected_output_path(root: Path, case: dict[str, Any]) -> Path:
    return root / "expected" / f"{case['name']}.txt"


def run_mock_case(
    forge: str,
    root: Path,
    case: dict[str, Any],
    home: Path,
    tmpdir: Path,
    workdir: Path,
) -> tuple[bool, str]:
    expected_path = expected_output_path(root, case)
    if not expected_path.is_file():
        return False, f"missing expected output file: {expected_path.relative_to(root).as_posix()}"

    if case.get("manifest"):
        invocation = [
            "run",
            "--json",
            "--manifest",
            str((root / case["manifest"]).resolve()),
        ]
    else:
        invocation = [
            "run",
            "--json",
            str((root / case["paths"][0]).resolve()),
        ]
    env = sanitized_env(root, case, home, tmpdir, mock=True)
    proc, failure = run_process([forge, *invocation], workdir, env, RUN_TIMEOUT_SECS)
    if failure or proc is None:
        return False, failure or "forge run failed to start"
    payload, parse_failure = _parse_json_stdout(proc, "forge run")
    if parse_failure or payload is None:
        return False, parse_failure or "forge run returned no JSON"

    status = payload.get("status")
    data = payload.get("data")
    if not isinstance(data, dict):
        data = {}
    error_info = payload.get("error")
    error_message = (
        str(error_info.get("message")) if isinstance(error_info, dict) and error_info.get("message") else ""
    )
    run_warnings = payload.get("warnings")
    if isinstance(run_warnings, list) and run_warnings:
        return False, f"mock run reported warnings: {run_warnings[0]}"

    expected_error = case.get("run_error")
    if expected_error is not None:
        if (
            proc.returncode != 1
            or status != "error"
            or expected_error not in error_message
        ):
            return (
                False,
                f"expected runtime error containing {expected_error!r}, got exit "
                f"{proc.returncode}, status={status!r}, error={error_message!r}",
            )
    elif proc.returncode != 0 or status != "success":
        return (
            False,
            f"mock run failed (exit {proc.returncode}, status={status!r}): "
            f"{error_message or 'no error message'}",
        )

    output = data.get("output")
    if output is None and expected_error is not None:
        output = []
    if not isinstance(output, list):
        return False, "forge run JSON has no data.output list"
    actual = "\n".join(str(line) for line in output)
    expected = expected_path.read_text(encoding="utf-8")
    if actual.rstrip("\n") != expected.rstrip("\n"):
        return (
            False,
            f"output mismatch: expected {expected!r}, got {actual!r}",
        )
    return True, "mock output matched"


def run_build_case(
    forge: str,
    root: Path,
    case: dict[str, Any],
    home: Path,
    tmpdir: Path,
) -> tuple[bool, str]:
    manifest = case.get("manifest")
    if manifest:
        invocations = [["build", "--dry-run", "--json", "--manifest", manifest]]
    else:
        invocations = [
            ["build", "--dry-run", "--json", path] for path in case["paths"]
        ]
    env = sanitized_env(root, case, home, tmpdir)
    kinds: list[str] = []
    for invocation in invocations:
        proc, failure = run_process([forge, *invocation], root, env, BUILD_TIMEOUT_SECS)
        if failure or proc is None:
            return False, failure or "forge build failed to start"
        payload, parse_failure = _parse_json_stdout(proc, "forge build")
        if parse_failure or payload is None:
            return False, parse_failure or "forge build returned no JSON"
        status = payload.get("status")
        error_info = payload.get("error")
        error_message = (
            str(error_info.get("message"))
            if isinstance(error_info, dict) and error_info.get("message")
            else ""
        )
        if proc.returncode != 0 or status != "success":
            return (
                False,
                f"forge build failed (exit {proc.returncode}, status={status!r}): "
                f"{error_message or 'no error message'}",
            )
        data = payload.get("data")
        if not isinstance(data, dict):
            data = {}
        kind = data.get("program_kind") or data.get("kind")
        if not isinstance(kind, str) or not kind:
            return False, "forge build JSON has no program_kind"
        kinds.append(kind)
    return True, f"build ok ({', '.join(kinds)})"


# ── Runner ────────────────────────────────────────────────────


def validate(root: Path = ROOT, forge: str | None = None) -> int:
    root = root.resolve()
    forge_value = forge or forge_binary()
    forge_path = Path(forge_value).expanduser()
    if not forge_path.is_absolute():
        forge_path = Path.cwd() / forge_path
    forge = str(forge_path.resolve())
    try:
        cases = load_cases(root)
    except ValidationError as exc:
        print(f"FAIL  manifest - {exc}")
        return 1

    try:
        uncovered = uncovered_forge_files(root, cases)
    except ValidationError as exc:
        print(f"FAIL  coverage - {exc}")
        return 1
    if uncovered:
        for rel in uncovered:
            print(f"FAIL  coverage - unlisted .forge file: {rel}")
        return 1

    cache_dir = root / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="validate-", dir=cache_dir) as temp_name:
        temp_root = Path(temp_name)
        home = temp_root / "home"
        home.mkdir()
        tmpdir = temp_root / "tmp"
        tmpdir.mkdir()
        work_root = temp_root / "work"
        work_root.mkdir()

        passed = broken = skipped = failed = 0
        for index, case in enumerate(cases):
            name = case["name"]
            if case.get("run") == "live_only" and not case.get("broken"):
                skipped += 1
                print(f"SKIP  {name} - live_only")
                continue

            outcome = run_case_check(forge, root, case, home, tmpdir)

            if case.get("broken"):
                if outcome["infrastructure"]:
                    failed += 1
                    print(
                        f"FAIL  {name} - broken case could not be checked: "
                        f"{outcome['infrastructure'][0]}"
                    )
                elif not outcome["errors"] and not outcome["runtime_errors"]:
                    failed += 1
                    print(
                        f"FAIL  {name} - broken case passed check; remove the "
                        f"broken mark: {case['broken']}"
                    )
                else:
                    broken += 1
                    print(f"BROKEN  {name} - {case['broken']}")
                continue

            if case.get("check") == "ok":
                failure = ok_check_failure(outcome)
            else:
                failure = expected_error_failure(case, outcome)
            if failure:
                failed += 1
                print(f"FAIL  {name} - {failure}")
                continue

            details: list[str] = []
            if case.get("check") == "error":
                details.append("expected errors reported")
            elif outcome["warnings"]:
                details.append(
                    f"check ok ({len(outcome['warnings'])} warning(s): "
                    f"{_warning_text(outcome['warnings'][0])})"
                )
            else:
                details.append("check ok")

            if case.get("run") == "mock":
                if outcome["warnings"]:
                    failed += 1
                    print(
                        f"FAIL  {name} - mock-runnable case has warnings: "
                        f"{_warning_text(outcome['warnings'][0])}"
                    )
                    continue
                workdir = work_root / f"{index:03d}"
                workdir.mkdir()
                ok, message = run_mock_case(
                    forge, root, case, home, tmpdir, workdir
                )
                if not ok:
                    failed += 1
                    print(f"FAIL  {name} - {message}")
                    continue
                details.append(message)

            if case.get("build"):
                ok, message = run_build_case(forge, root, case, home, tmpdir)
                if not ok:
                    failed += 1
                    print(f"FAIL  {name} - {message}")
                    continue
                details.append(message)

            if case.get("reason") and case.get("run") != "mock":
                if case.get("build"):
                    details.append(f"note: {case['reason']}")
                else:
                    details.append(f"check only: {case['reason']}")

            passed += 1
            print(f"PASS  {name} - {'; '.join(details)}")

        total = len(cases)
        print(
            f"\n{passed} passed, {broken} broken, {skipped} skipped, "
            f"{failed} failed, {total} total"
        )
        return 1 if failed else 0


def main() -> int:
    return validate(ROOT, forge_binary())


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValidationError as exc:
        sys.exit(f"FAIL  {exc}")
