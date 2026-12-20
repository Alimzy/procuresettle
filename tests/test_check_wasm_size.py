import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-wasm-size.py"


def run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class CheckWasmSizeJsonTests(unittest.TestCase):
    def test_json_within_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            wasm = Path(tmp) / "a.wasm"
            wasm.write_bytes(b"\x00asm1234")
            result = run(str(wasm), "--max-size", "100", "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["wasm"], str(wasm.resolve()))
            self.assertEqual(payload["size_bytes"], 8)
            self.assertEqual(payload["max_size_bytes"], 100)
            self.assertEqual(payload["sha256"], hashlib.sha256(b"\x00asm1234").hexdigest())
            self.assertIs(payload["within_limit"], True)

    def test_json_over_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            wasm = Path(tmp) / "a.wasm"
            wasm.write_bytes(b"x" * 50)
            result = run(str(wasm), "--max-size", "10", "--json")
            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["size_bytes"], 50)
            self.assertIs(payload["within_limit"], False)

    def test_plain_text_default_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            wasm = Path(tmp) / "a.wasm"
            wasm.write_bytes(b"abc")
            result = run(str(wasm), "--max-size", "100")
            self.assertEqual(result.returncode, 0)
            self.assertIn("PASS: WASM is within", result.stdout)


if __name__ == "__main__":
    unittest.main()
