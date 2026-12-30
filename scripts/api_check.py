#!/usr/bin/env python3
"""Shared helpers for the `forge serve` API smoke tests (standard library only)."""

from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def forge_binary() -> str:
    forge = os.environ.get("FORGE")
    if not forge:
        sys.exit("FORGE is not set (path to the forge binary, e.g. FORGE=/path/to/forge)")
    return forge


def resolve_forge() -> str:
    forge_path = Path(forge_binary()).expanduser()
    return str((forge_path if forge_path.is_absolute() else Path.cwd() / forge_path).resolve())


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


def wait_ready(
    base: str,
    proc: subprocess.Popen,
    log_path: Path,
    probe: str = "/pages",
    timeout: float = 45.0,
    ready=None,
) -> None:
    deadline = time.monotonic() + timeout
    last_error = "no response"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            raise AssertionError(f"forge serve exited early (code {proc.returncode}):\n{log}")
        try:
            status, data = get_json(base + probe, timeout=2.0)
            if status == 200 and isinstance(data, dict) and (ready(data) if ready else data.get("status") == "ok"):
                return
            last_error = f"HTTP {status}: {data!r}"
        except AssertionError as exc:
            last_error = str(exc)
        time.sleep(0.25)
    log = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
    raise AssertionError(f"server did not become ready in {timeout}s ({last_error}):\n{log}")


@contextlib.contextmanager
def serve(
    forge: str,
    server: Path,
    shared: Path | list[Path] | tuple[Path, ...],
    config: Path,
    work: Path,
    probe: str = "/pages",
    ready=None,
):
    """Start `forge serve` with the mock provider in `work`; stop it on exit."""
    work.mkdir(parents=True, exist_ok=True)
    (work / "home").mkdir(exist_ok=True)
    (work / "tmp").mkdir(exist_ok=True)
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
    shared_paths = [shared] if isinstance(shared, Path) else list(shared)
    source_args: list[str] = []
    for source in shared_paths:
        source_args.extend(["-s", str(source)])
    with log_path.open("wb") as log:
        proc = subprocess.Popen(
            [forge, "serve", "--port", str(port), "--host", "127.0.0.1",
             str(server), *source_args],
            cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            wait_ready(base, proc, log_path, probe, ready=ready)
            yield base
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def report_failure(exc: AssertionError, log_path: Path) -> None:
    print(f"FAIL: {exc}", file=sys.stderr)
    if log_path.is_file():
        log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
        if log_tail.strip():
            print("--- forge serve log ---", file=sys.stderr)
            print(log_tail, file=sys.stderr)
