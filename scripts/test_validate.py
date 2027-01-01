#!/usr/bin/env python3
"""Self-tests for scripts/validate.py (standard library only).

Uses a fake `forge` executable and temporary generated repositories so the
validator's failure modes can be exercised without a FORGE binary.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"


def load_validator():
    sys.dont_write_bytecode = True
    path = Path(__file__).with_name("validate.py")
    spec = importlib.util.spec_from_file_location("forge_examples_validate", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


VALIDATE = load_validator()


def toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(item) for item in value) + "]"
    raise TypeError(f"unsupported TOML value: {value!r}")


def write_manifest(root: Path, cases: list[dict]) -> None:
    lines = ["# generated self-test manifest", ""]
    for case in cases:
        lines.append("[[cases]]")
        for key, value in case.items():
            lines.append(f"{key} = {toml_value(value)}")
        lines.append("")
    (root / "validation.toml").write_text("\n".join(lines), encoding="utf-8")


def write_fake_forge(root: Path, behavior: dict) -> Path:
    (root / "behavior.json").write_text(json.dumps(behavior), encoding="utf-8")
    fake = root / "fake_forge.py"
    fake.write_text(
        f"#!{Path(sys.executable).resolve()}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        "behavior = json.loads(Path(__file__).with_name('behavior.json').read_text())\n"
        "command = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "Path(__file__).with_name('argv.json').write_text(json.dumps(sys.argv[1:]))\n"
        "response = behavior.get(command) or behavior.get('default')\n"
        "if response is None:\n"
        "    sys.exit('no fake response for ' + command)\n"
        "print(json.dumps(response['envelope']))\n"
        "sys.exit(response['exit'])\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    return fake


def envelope(status: str, data: dict, error: dict | None = None) -> dict:
    return {
        "status": status,
        "command": "fake",
        "data": data,
        "warnings": [],
        "error": error,
    }


CHECK_OK = {
    "exit": 0,
    "envelope": envelope("success", {"diagnostics": []}),
}
CHECK_WARNING = {
    "exit": 2,
    "envelope": envelope(
        "warning",
        {
            "diagnostics": [
                {
                    "code": "W040",
                    "severity": "warning",
                    "message": "lifecycle guard is too complex",
                    "file": "warned.forge",
                    "line": 1,
                }
            ]
        },
    ),
}
CHECK_ERROR_OTHER = {
    "exit": 1,
    "envelope": envelope(
        "error",
        {
            "diagnostics": [
                {
                    "code": "E150",
                    "severity": "error",
                    "message": "command result used before checking confidence dispatch",
                    "file": "bad.forge",
                    "line": 1,
                }
            ]
        },
        error={"type": "check", "code": "E150", "message": "1 error(s) in 1 file(s)"},
    ),
}
RUN_OK = {
    "exit": 0,
    "envelope": envelope("success", {"output": ["hello"], "result": None}),
}


def run_validator(root: Path, fake: Path) -> tuple[int, str]:
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = VALIDATE.validate(root, str(fake))
    return code, output.getvalue()


class ValidatorSelfTests(unittest.TestCase):
    def setUp(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self._temp = tempfile.TemporaryDirectory(prefix="test-validate-", dir=CACHE)
        self.root = Path(self._temp.name)
        try:
            subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        except OSError:
            pass  # Without git, validate.py falls back to walking the tree.

    def tearDown(self):
        self._temp.cleanup()

    def make_file(self, rel: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fn main\n  say \"test\"\n", encoding="utf-8")

    def test_wrong_output(self):
        case = {
            "name": "mock_case",
            "paths": ["mock_case.forge"],
            "check": "ok",
            "run": "mock",
        }
        write_manifest(self.root, [case])
        self.make_file("mock_case.forge")
        expected = self.root / "expected" / "mock_case.txt"
        expected.parent.mkdir()
        expected.write_text("expected line\n", encoding="utf-8")
        fake = write_fake_forge(
            self.root,
            {
                "check": CHECK_OK,
                "run": {
                    "exit": 0,
                    "envelope": envelope("success", {"output": ["wrong line"]}),
                },
            },
        )
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 1)
        self.assertIn("FAIL  mock_case", output)
        self.assertIn("output mismatch", output)

    def test_unlisted_file(self):
        case = {
            "name": "listed",
            "paths": ["wiki/listed.forge"],
            "check": "ok",
            "reason": "self-test",
        }
        write_manifest(self.root, [case])
        self.make_file("wiki/listed.forge")
        self.make_file("wiki/unlisted.forge")
        fake = write_fake_forge(self.root, {"default": CHECK_OK})
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 1)
        self.assertIn("wiki/unlisted.forge", output)
        self.assertIn("unlisted .forge file", output)

    def test_unexpected_warning_in_mock_case(self):
        case = {
            "name": "warned_mock",
            "paths": ["warned.forge"],
            "check": "ok",
            "run": "mock",
        }
        write_manifest(self.root, [case])
        self.make_file("warned.forge")
        expected = self.root / "expected" / "warned_mock.txt"
        expected.parent.mkdir()
        expected.write_text("hello\n", encoding="utf-8")
        fake = write_fake_forge(
            self.root,
            {"check": CHECK_WARNING, "run": RUN_OK},
        )
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 1)
        self.assertIn("FAIL  warned_mock", output)
        self.assertIn("mock-runnable case has warnings", output)
        self.assertIn("W040", output)

    def test_error_expected_but_another_reported(self):
        case = {
            "name": "expected_error",
            "paths": ["bad.forge"],
            "check": "error",
            "expect": ["E160"],
        }
        write_manifest(self.root, [case])
        self.make_file("bad.forge")
        fake = write_fake_forge(self.root, {"check": CHECK_ERROR_OTHER})
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 1)
        self.assertIn("FAIL  expected_error", output)
        self.assertIn("missing expected diagnostic(s)", output)
        self.assertIn("E160", output)
        self.assertIn("E150", output)

    def test_matching_mock_case_passes(self):
        case = {
            "name": "mock_ok",
            "paths": ["mock_ok.forge"],
            "check": "ok",
            "run": "mock",
        }
        write_manifest(self.root, [case])
        self.make_file("mock_ok.forge")
        expected = self.root / "expected" / "mock_ok.txt"
        expected.parent.mkdir()
        expected.write_text("hello\n", encoding="utf-8")
        fake = write_fake_forge(self.root, {"check": CHECK_OK, "run": RUN_OK})
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 0)
        self.assertIn("PASS  mock_ok", output)
        self.assertIn("1 passed, 0 skipped, 0 failed, 1 total", output)

    def test_relative_forge_path_works_for_mock_runs(self):
        case = {
            "name": "relative_ok",
            "paths": ["relative_ok.forge"],
            "check": "ok",
            "run": "mock",
        }
        write_manifest(self.root, [case])
        self.make_file("relative_ok.forge")
        expected = self.root / "expected" / "relative_ok.txt"
        expected.parent.mkdir()
        expected.write_text("hello\n", encoding="utf-8")
        fake = write_fake_forge(self.root, {"check": CHECK_OK, "run": RUN_OK})
        relative = os.path.relpath(fake, Path.cwd())
        code, output = run_validator(self.root, relative)
        self.assertEqual(code, 0)
        self.assertIn("PASS  relative_ok", output)

    def test_replay_case_passes_fixtures(self):
        case = {
            "name": "replay_ok",
            "paths": ["replay.forge"],
            "check": "ok",
            "run": "test",
            "fixtures": "recording.json",
        }
        write_manifest(self.root, [case])
        self.make_file("replay.forge")
        expected = self.root / "expected" / "replay_ok.txt"
        expected.parent.mkdir()
        expected.write_text("hello\n", encoding="utf-8")
        fake = write_fake_forge(self.root, {"check": CHECK_OK, "test": RUN_OK})
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 0)
        self.assertIn("PASS  replay_ok", output)
        self.assertIn("replay output matched", output)
        argv = json.loads((self.root / "argv.json").read_text(encoding="utf-8"))
        self.assertEqual(argv[:2], ["test", "--json"])
        self.assertIn("--fixtures", argv)
        self.assertEqual(
            argv[argv.index("--fixtures") + 1],
            str((self.root / "recording.json").resolve()),
        )

    def test_replay_case_reports_missing_recording(self):
        case = {
            "name": "replay_miss",
            "paths": ["changed.forge"],
            "check": "ok",
            "run": "test",
            "run_error": "no recorded response",
        }
        write_manifest(self.root, [case])
        self.make_file("changed.forge")
        expected = self.root / "expected" / "replay_miss.txt"
        expected.parent.mkdir()
        expected.write_text("", encoding="utf-8")
        fake = write_fake_forge(
            self.root,
            {
                "check": CHECK_OK,
                "test": {
                    "exit": 1,
                    "envelope": envelope(
                        "error",
                        {"output": []},
                        error={
                            "type": "runtime",
                            "message": "no recorded response for provider 'mock'",
                        },
                    ),
                },
            },
        )
        code, output = run_validator(self.root, fake)
        self.assertEqual(code, 0)
        self.assertIn("PASS  replay_miss", output)
        self.assertIn("replay output matched", output)


if __name__ == "__main__":
    unittest.main()
