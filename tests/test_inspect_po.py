#!/usr/bin/env python3
"""Offline tests for the purchase-order inspection helper."""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "inspect-po.py"
CONTRACT_ID = "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC"

_spec = importlib.util.spec_from_file_location("inspect_po", SCRIPT)
assert _spec is not None and _spec.loader is not None
inspect_po = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inspect_po)


def run_main(*args: str) -> int:
    """Invoke main() with a synthetic command line."""
    with mock.patch.object(sys, "argv", ["inspect-po.py", *args]):
        return inspect_po.main()


def fake_urlopen(payload: object) -> mock.MagicMock:
    """Return a urlopen replacement whose response yields payload as JSON."""
    response = mock.MagicMock()
    response.__enter__.return_value = io.StringIO(json.dumps(payload))
    return mock.MagicMock(return_value=response)


class PoIdValidationTests(unittest.TestCase):
    def test_negative_po_id_is_rejected(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            run_main("--contract-id", CONTRACT_ID, "--po-id", "-1")

        self.assertEqual(caught.exception.code, 2)

    def test_po_id_above_u64_range_is_rejected(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            run_main("--contract-id", CONTRACT_ID, "--po-id", str(2**64))

        self.assertEqual(caught.exception.code, 2)

    def test_u64_boundary_is_accepted(self) -> None:
        with mock.patch.object(inspect_po.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout='{"line_ids": []}', stderr=""
            )
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                code = run_main("--contract-id", CONTRACT_ID, "--po-id", str(2**64 - 1))

        self.assertEqual(code, 0)
        self.assertEqual(run.call_count, 1)


class NetworkSelectionTests(unittest.TestCase):
    def test_network_and_rpc_url_are_mutually_exclusive(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            run_main(
                "--contract-id",
                CONTRACT_ID,
                "--po-id",
                "1",
                "--network",
                "testnet",
                "--rpc-url",
                "https://rpc.example.com",
            )

        self.assertEqual(caught.exception.code, 2)


class RpcPassphraseTests(unittest.TestCase):
    def test_non_http_url_is_rejected(self) -> None:
        for url in ("ftp://rpc.example.com", "rpc.example.com", ""):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    inspect_po.rpc_passphrase(url)

    def test_json_rpc_error_is_reported(self) -> None:
        with mock.patch.object(
            inspect_po,
            "urlopen",
            fake_urlopen({"jsonrpc": "2.0", "id": 1, "error": {"code": -1, "message": "boom"}}),
        ):
            with self.assertRaises(ValueError):
                inspect_po.rpc_passphrase("https://rpc.example.com")

    def test_valid_response_returns_passphrase(self) -> None:
        with mock.patch.object(
            inspect_po,
            "urlopen",
            fake_urlopen({"jsonrpc": "2.0", "id": 1, "result": {"passphrase": "Test SDF Network ; September 2015"}}),
        ):
            passphrase = inspect_po.rpc_passphrase("https://rpc.example.com")

        self.assertEqual(passphrase, "Test SDF Network ; September 2015")


class MainOutputTests(unittest.TestCase):
    def invoke(self, header: dict, lines: dict) -> list[list[str]]:
        """Run main() with a fake CLI that answers get_po and get_line."""
        responses = {"get_po": header, "get_line": lines}
        calls: list[list[str]] = []

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            calls.append(command)
            method = command[command.index("--") + 1]
            if method == "get_line":
                line_id = command[command.index("--line_id") + 1]
                stdout = json.dumps(responses["get_line"][line_id])
            else:
                stdout = json.dumps(responses["get_po"])
            return subprocess.CompletedProcess(
                args=command, returncode=0, stdout=stdout, stderr=""
            )

        with mock.patch.object(inspect_po.subprocess, "run", fake_run):
            code = run_main("--contract-id", CONTRACT_ID, "--po-id", "1001")

        self.assertEqual(code, 0)
        return calls

    def test_prints_header_and_every_line_as_json(self) -> None:
        header = {"po_id": 1001, "line_ids": [1, 2]}
        lines = {"1": {"line_id": 1, "ordered_quantity": 10}, "2": {"line_id": 2, "ordered_quantity": 5}}
        stdout = io.StringIO()
        with mock.patch("sys.stdout", stdout):
            calls = self.invoke(header, lines)

        document = json.loads(stdout.getvalue())
        self.assertEqual(document["header"], header)
        self.assertEqual(document["lines"], [lines["1"], lines["2"]])
        self.assertEqual([call[call.index("--") + 1] for call in calls], ["get_po", "get_line", "get_line"])
        self.assertIn("1", calls[1][calls[1].index("--line_id") + 1])

    def test_called_process_error_returns_one(self) -> None:
        error = subprocess.CalledProcessError(returncode=1, cmd=["stellar"])
        with mock.patch.object(inspect_po.subprocess, "run", side_effect=error):
            code = run_main("--contract-id", CONTRACT_ID, "--po-id", "1001")

        self.assertEqual(code, 1)

    def test_malformed_json_returns_one(self) -> None:
        with mock.patch.object(
            inspect_po.subprocess,
            "run",
            mock.MagicMock(return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="not json", stderr="")),
        ):
            with mock.patch("sys.stderr", new_callable=io.StringIO):
                code = run_main("--contract-id", CONTRACT_ID, "--po-id", "1001")

        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
