#!/usr/bin/env python3
"""Validate the FORGE examples in this repo against a FORGE binary.

`validation.toml` drives `forge check/run/build --json`. Check evaluates exit
code, status and diagnostics; `expect` matches error codes or messages, and
`merge` composes paths in one check. `manifest` passes `--manifest` and
`config` sets FORGE_CONFIG. Mock runs execute in a clean directory with
FORGE_MOCK=1 and compare with `expected/<name>.txt` (warning-free);
`run_error` expects a runtime error substring. `live_only` cases are checked
but not run. `build` runs `forge build --dry-run --json` for validation and
kind. `broken` showcases fail the run if their check unexpectedly passes.

Coverage: every `.forge` file git reports must be in a case's paths or a
manifest's [build] entry/sources.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK_TIMEOUT = RUN_TIMEOUT = BUILD_TIMEOUT = 120
KNOWN_FIELDS = {
    "name", "paths", "check", "expect", "merge", "manifest", "config",
    "run", "reason", "build", "broken", "run_error",
}

class ValidationError(Exception):
    """Invalid manifest or coverage failure."""

class ForgeError(Exception):
    """A forge invocation failed to start, timed out, or returned no envelope."""

def forge_binary() -> str:
    forge = os.environ.get("FORGE")
    if not forge:
        sys.exit("FORGE is not set (path to the forge binary, e.g. FORGE=/path/to/forge)")
    return forge

def load_cases(root: Path) -> list[dict]:
    document = tomllib.loads((root / "validation.toml").read_text(encoding="utf-8"))
    cases = document["cases"]
    seen: set[str] = set()
    for index, case in enumerate(cases):
        unknown = sorted(set(case) - KNOWN_FIELDS)
        if unknown:
            raise ValidationError(
                f"case {case.get('name', index + 1)!r}: unknown field(s): {', '.join(unknown)}"
            )
        name = case["name"]
        if name in seen:
            raise ValidationError(f"duplicate case name: {name!r}")
        seen.add(name)
        if case.get("check") not in ("ok", "error"):
            raise ValidationError(f"case {name!r} has invalid `check` (expected ok or error)")
        if case.get("run") is not None and case["run"] not in ("mock", "live_only"):
            raise ValidationError(f"case {name!r} has invalid `run` (expected mock or live_only)")
    return cases

def git_forge_files(root: Path) -> set[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
         "--exclude-standard", "--", "*.forge"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise ValidationError(f"git ls-files failed: {proc.stderr.strip()}")
    return {path for path in proc.stdout.split("\0") if path}

def manifest_sources(root: Path, manifest_rel: str) -> set[str]:
    manifest_path = root / manifest_rel
    build = tomllib.loads(manifest_path.read_text(encoding="utf-8")).get("build", {})
    covered: set[str] = set()
    for rel in [build.get("entry"), *(build.get("sources") or [])]:
        if not rel:
            continue
        try:
            target = (manifest_path.parent / rel).resolve()
            covered.add(target.relative_to(root.resolve()).as_posix())
        except ValueError:
            pass
    return covered

def uncovered_forge_files(root: Path, cases: list[dict]) -> list[str]:
    covered: set[str] = set()
    for case in cases:
        covered.update(Path(path).as_posix() for path in case["paths"])
        if case.get("manifest"):
            covered.update(manifest_sources(root, case["manifest"]))
    return sorted(git_forge_files(root) - covered)

def run_forge(
    forge: str, args: list[str], cwd: Path, env: dict[str, str], timeout: int
) -> tuple[int, dict]:
    """Run forge with --json and return its exit code and parsed envelope."""
    try:
        proc = subprocess.run(
            [forge, *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ForgeError(f"failed to run forge {args[0]}: {exc}") from exc
    try:
        envelope = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        last = lines[-1] if lines else "no output"
        raise ForgeError(
            f"forge {args[0]} exited {proc.returncode} without valid JSON: {exc} ({last})"
        ) from exc
    if not isinstance(envelope, dict):
        raise ForgeError(f"forge {args[0]} JSON output is not an object")
    return proc.returncode, envelope

def sanitized_env(
    root: Path, case: dict, home: Path, tmpdir: Path, mock: bool = False
) -> dict[str, str]:
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "TMPDIR": str(tmpdir)}
    if case.get("config"):
        env["FORGE_CONFIG"] = str((root / case["config"]).resolve())
    if mock:
        env["FORGE_MOCK"] = "1"
    return env

def warning_text(diag: dict) -> str:
    return f"{diag.get('code', '?')}: {diag.get('message', '')}"

def error_text(diag: dict) -> str:
    return f"[{diag.get('code', '?')}] {diag.get('message', '')}"

def run_case_check(forge: str, root: Path, case: dict, home: Path, tmpdir: Path) -> dict:
    outcome = {"errors": [], "warnings": [], "runtime_errors": [], "failures": []}
    common = ["check", "--json"]
    if case.get("manifest"):
        common += ["--manifest", case["manifest"]]
    paths = case["paths"]
    invocations = [common + ["--merge", *paths]] if case.get("merge") else [
        common + [path] for path in paths
    ]
    env = sanitized_env(root, case, home, tmpdir)
    for args in invocations:
        code, envelope = run_forge(forge, args, root, env, CHECK_TIMEOUT)
        diagnostics = (envelope.get("data") or {}).get("diagnostics") or []
        invocation_errors = []
        for diag in diagnostics:
            severity = diag.get("severity")
            if severity == "error":
                outcome["errors"].append(diag)
                invocation_errors.append(diag)
            elif severity == "warning":
                outcome["warnings"].append(diag)
        status = envelope.get("status")
        if (code == 1 or status == "error") and not invocation_errors:
            message = (envelope.get("error") or {}).get("message")
            outcome["runtime_errors"].append(str(message or f"exit {code}, status {status!r}"))
        if code not in (0, 1, 2):
            outcome["failures"].append(f"forge check exited with code {code}")
        if status not in ("success", "warning", "error"):
            outcome["failures"].append(f"forge check returned status {status!r}")
    return outcome

def ok_check_failure(outcome: dict) -> str | None:
    if outcome["failures"]:
        return outcome["failures"][0]
    if outcome["errors"]:
        return "unexpected checker error: " + error_text(outcome["errors"][0])
    if outcome["runtime_errors"]:
        return f"unexpected check failure: {outcome['runtime_errors'][0]}"
    return None

def expected_error_failure(case: dict, outcome: dict) -> str | None:
    if outcome["failures"]:
        return outcome["failures"][0]
    if not outcome["errors"]:
        if outcome["runtime_errors"]:
            return f"expected checker errors but check failed at runtime: {outcome['runtime_errors'][0]}"
        return "expected checker errors but none were reported"
    errors = outcome["errors"]
    missing = [
        expected for expected in case.get("expect", [])
        if not any(str(d.get("code")) == expected or expected in str(d.get("message", ""))
                   for d in errors)
    ]
    if missing:
        reported = "; ".join(error_text(diag) for diag in errors[:3])
        return f"missing expected diagnostic(s) {missing}; reported: {reported}"
    return None

def run_mock_case(
    forge: str, root: Path, case: dict, home: Path, tmpdir: Path, workdir: Path
) -> tuple[bool, str]:
    expected_path = root / "expected" / f"{case['name']}.txt"
    if not expected_path.is_file():
        return False, f"missing expected output file: {expected_path.relative_to(root).as_posix()}"
    if case.get("manifest"):
        args = ["run", "--json", "--manifest", str((root / case["manifest"]).resolve())]
    else:
        args = ["run", "--json", str((root / case["paths"][0]).resolve())]
    env = sanitized_env(root, case, home, tmpdir, mock=True)
    code, envelope = run_forge(forge, args, workdir, env, RUN_TIMEOUT)
    status = envelope.get("status")
    error_message = str((envelope.get("error") or {}).get("message") or "")
    warnings = envelope.get("warnings")
    if warnings:
        return False, f"mock run reported warnings: {warnings[0]}"
    expected_error = case.get("run_error")
    if expected_error is not None:
        if code != 1 or status != "error" or expected_error not in error_message:
            return False, (f"expected runtime error containing {expected_error!r}, got exit {code}, "
                           f"status={status!r}, error={error_message!r}")
    elif code != 0 or status != "success":
        return False, (f"mock run failed (exit {code}, status={status!r}): "
                       f"{error_message or 'no error message'}")
    output = (envelope.get("data") or {}).get("output")
    if output is None and expected_error is not None:
        output = []
    if not isinstance(output, list):
        return False, "forge run JSON has no data.output list"
    actual = "\n".join(str(line) for line in output)
    expected = expected_path.read_text(encoding="utf-8")
    if actual.rstrip("\n") != expected.rstrip("\n"):
        return False, f"output mismatch: expected {expected!r}, got {actual!r}"
    return True, "mock output matched"

def run_build_case(forge: str, root: Path, case: dict, home: Path, tmpdir: Path) -> tuple[bool, str]:
    if case.get("manifest"):
        invocations = [["build", "--dry-run", "--json", "--manifest", case["manifest"]]]
    else:
        invocations = [["build", "--dry-run", "--json", path] for path in case["paths"]]
    env = sanitized_env(root, case, home, tmpdir)
    kinds: list[str] = []
    for args in invocations:
        code, envelope = run_forge(forge, args, root, env, BUILD_TIMEOUT)
        status = envelope.get("status")
        error_message = (envelope.get("error") or {}).get("message")
        if code != 0 or status != "success":
            return False, (f"forge build failed (exit {code}, status={status!r}): "
                           f"{error_message or 'no error message'}")
        kind = (envelope.get("data") or {}).get("program_kind")
        if not isinstance(kind, str) or not kind:
            return False, "forge build JSON has no program_kind"
        kinds.append(kind)
    return True, f"build ok ({', '.join(kinds)})"

def validate(root: Path = ROOT, forge: str | None = None) -> int:
    root = root.resolve()
    forge_path = Path(forge or forge_binary()).expanduser()
    forge = str((forge_path if forge_path.is_absolute() else Path.cwd() / forge_path).resolve())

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

    cache = root / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="validate-", dir=cache) as temp_name:
        temp = Path(temp_name)
        home, tmpdir, work_root = temp / "home", temp / "tmp", temp / "work"
        for directory in (home, tmpdir, work_root):
            directory.mkdir()

        passed = broken = failed = 0
        for index, case in enumerate(cases):
            name = case["name"]
            try:
                outcome = run_case_check(forge, root, case, home, tmpdir)
                if case.get("broken"):
                    if ok_check_failure(outcome) is None:
                        failed += 1
                        print(f"FAIL  {name} - broken case passed check; remove the broken mark: "
                              f"{case['broken']}")
                    else:
                        broken += 1
                        print(f"BROKEN  {name} - {case['broken']}")
                    continue

                failure = (ok_check_failure(outcome) if case["check"] == "ok"
                           else expected_error_failure(case, outcome))
                if failure:
                    failed += 1
                    print(f"FAIL  {name} - {failure}")
                    continue

                details: list[str] = []
                if case["check"] == "error":
                    details.append("expected errors reported")
                elif outcome["warnings"]:
                    details.append(f"check ok ({len(outcome['warnings'])} warning(s): "
                                   f"{warning_text(outcome['warnings'][0])})")
                else:
                    details.append("check ok")

                if case.get("run") == "mock":
                    if outcome["warnings"]:
                        failed += 1
                        print(f"FAIL  {name} - mock-runnable case has warnings: "
                              f"{warning_text(outcome['warnings'][0])}")
                        continue
                    workdir = work_root / f"{index:03d}"
                    workdir.mkdir()
                    ok, message = run_mock_case(forge, root, case, home, tmpdir, workdir)
                    if not ok:
                        failed += 1
                        print(f"FAIL  {name} - {message}")
                        continue
                    details.append(message)
                elif case.get("run") == "live_only":
                    details.append("run skipped: live_only")

                if case.get("build"):
                    ok, message = run_build_case(forge, root, case, home, tmpdir)
                    if not ok:
                        failed += 1
                        print(f"FAIL  {name} - {message}")
                        continue
                    details.append(message)

                if case.get("reason") and case.get("run") not in ("mock", "live_only"):
                    details.append(("note: " if case.get("build") else "check only: ") + case["reason"])
                passed += 1
                print(f"PASS  {name} - {'; '.join(details)}")
            except ForgeError as exc:
                failed += 1
                print(f"FAIL  {name} - {exc}")

        print(f"\n{passed} passed, {broken} broken, 0 skipped, {failed} failed, "
              f"{len(cases)} total")
        return 1 if failed else 0

def main() -> int:
    return validate(ROOT, forge_binary())


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValidationError as exc:
        sys.exit(f"FAIL  {exc}")
