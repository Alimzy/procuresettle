#!/usr/bin/env python3
"""Offline CLI tests for the Testnet funding helper."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "fund-testnet-account.sh"

VALID_KEY = "G" + "A" * 55
MALFORMED_KEYS = (
    "S" + "A" * 55,  # wrong prefix
    "G" + "A" * 54,  # too short
    "G" + "A" * 56,  # too long
    "G" + "a" * 55,  # lowercase is not base32
    "G" + "1" * 55,  # "1" is not in the base32 alphabet
)


class FundTestnetAccountTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = Path(self._temp.name)
        self.marker = self.temp / "curl-called"
        bin_dir = self.temp / "bin"
        bin_dir.mkdir()
        # The shim records any network call; the script must exit before curl.
        shim = bin_dir / "curl"
        shim.write_text(
            "#!/usr/bin/env bash\necho \"$*\" >> \"$FAKE_CURL_MARKER\"\nexit 1\n",
            encoding="utf-8",
        )
        shim.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_CURL_MARKER": str(self.marker),
        }

    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
            env=self.env,
        )

    def assert_rejected(self, *args: str) -> None:
        result = self.run_script(*args)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Error", result.stderr)
        self.assertFalse(self.marker.exists(), "curl ran for invalid input")

    def test_help_documents_every_option(self) -> None:
        for flag in ("--help", "-h"):
            with self.subTest(flag=flag):
                result = self.run_script(flag)

                self.assertEqual(result.returncode, 0, result.stderr)
                for option in ("--timeout", "--interval", "--curl-timeout"):
                    self.assertIn(option, result.stdout)
                self.assertIn("<G...PUBLIC_KEY>", result.stdout)

    def test_missing_public_key_is_rejected(self) -> None:
        self.assert_rejected()

    def test_malformed_public_keys_are_rejected_offline(self) -> None:
        for key in MALFORMED_KEYS:
            with self.subTest(key=key):
                self.assert_rejected(key)

    def test_invalid_numeric_options_are_rejected(self) -> None:
        for option in ("--timeout", "--interval", "--curl-timeout"):
            for value in ("0", "-5", "abc"):
                with self.subTest(option=option, value=value):
                    self.assert_rejected(option, value, VALID_KEY)

    def test_numeric_option_without_value_is_rejected(self) -> None:
        for option in ("--timeout", "--interval", "--curl-timeout"):
            with self.subTest(option=option):
                self.assert_rejected(option)

    def test_unknown_flag_is_rejected(self) -> None:
        self.assert_rejected("--bogus", VALID_KEY)

    def test_extra_positional_argument_is_rejected(self) -> None:
        self.assert_rejected(VALID_KEY, VALID_KEY)


if __name__ == "__main__":
    unittest.main()
