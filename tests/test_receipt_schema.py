#!/usr/bin/env python3
"""Validate the receipt-input JSON schema and its example payloads.

The project ships no JSON Schema validator dependency, so this module reads the
schema and checks the subset of Draft 2020-12 keywords the schema uses: ``$ref``
into ``$defs``, ``type``, ``required``, ``properties``,
``additionalProperties``, ``items``, ``minItems``, ``maxItems`` and ``minimum``.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
EXAMPLES = ROOT / "examples"
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"

JSON_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "number": (int, float),
    "integer": int,
}


def load(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve(root: dict, ref: str) -> dict:
    """Resolve a local ``#/$defs/<name>`` reference."""
    prefix = "#/$defs/"
    if not ref.startswith(prefix):
        raise ValueError(f"unsupported reference: {ref}")
    return root["$defs"][ref[len(prefix) :]]


def errors_for(instance: object, schema: dict, root: dict, path: str = "$") -> list[str]:
    """Return every violation found in ``instance``, without external packages."""
    if "$ref" in schema:
        return errors_for(instance, resolve(root, schema["$ref"]), root, path)

    errors: list[str] = []
    expected = schema.get("type")
    if expected:
        python_type = JSON_TYPES[expected]
        if isinstance(instance, bool) and expected != "boolean":
            errors.append(f"{path}: expected {expected}")
            return errors
        if not isinstance(instance, python_type):
            errors.append(f"{path}: expected {expected}, got {type(instance).__name__}")
            return errors

    if isinstance(instance, dict):
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: missing required property {name!r}")
        properties = schema.get("properties", {})
        for name, value in instance.items():
            if name in properties:
                errors.extend(errors_for(value, properties[name], root, f"{path}.{name}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected property {name!r}")
    elif isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for index, item in enumerate(instance):
                errors.extend(errors_for(item, schema["items"], root, f"{path}[{index}]"))
    elif "minimum" in schema and instance < schema["minimum"]:
        errors.append(f"{path}: below minimum {schema['minimum']}")

    return errors


class ReceiptSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = load(SCHEMAS / "receipt-input.schema.json")
        self.assertIsInstance(self.schema, dict)

    def validate(self, instance: object) -> list[str]:
        return errors_for(instance, self.schema, self.schema)

    def test_schema_declares_draft_2020_12(self) -> None:
        self.assertEqual(self.schema["$schema"], DRAFT_2020_12)
        line_schema = load(SCHEMAS / "line-input.schema.json")
        self.assertEqual(line_schema["$schema"], DRAFT_2020_12)

    def test_every_reference_resolves(self) -> None:
        refs = []

        def walk(node: object) -> None:
            if isinstance(node, dict):
                if "$ref" in node:
                    refs.append(node["$ref"])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(self.schema)
        self.assertTrue(refs, "schema defines no references")
        for ref in refs:
            with self.subTest(ref=ref):
                target = resolve(self.schema, ref)
                self.assertEqual(target["required"], ["line_id", "quantity_delta"])

    def test_valid_receipt_example_matches_schema(self) -> None:
        self.assertEqual(self.validate(load(SCHEMAS / "examples" / "valid-receipt.json")), [])

    def test_shipped_receipt_examples_match_schema(self) -> None:
        # The examples wrap the submission with the purchase-order id that the
        # CLI passes separately, so validate the submission portion.
        for name in ("receipt-partial.json", "receipt-full.json"):
            with self.subTest(example=name):
                document = load(EXAMPLES / name)
                self.assertIsInstance(document, dict)
                submission = {key: value for key, value in document.items() if key != "po_id"}
                self.assertEqual(self.validate(submission), [])

    def test_invalid_payloads_are_rejected(self) -> None:
        valid = load(SCHEMAS / "examples" / "valid-receipt.json")
        self.assertIsInstance(valid, dict)
        quantity = dict(valid["quantities"][0])
        cases = {
            "missing receipt_id": {"quantities": [quantity]},
            "empty quantities": {"receipt_id": 1, "quantities": []},
            "zero line_id": {"receipt_id": 1, "quantities": [{**quantity, "line_id": 0}]},
            "zero quantity": {"receipt_id": 1, "quantities": [{**quantity, "quantity_delta": 0}]},
            "extra property": {"receipt_id": 1, "quantities": [quantity], "extra": True},
            "nine quantities": {"receipt_id": 1, "quantities": [quantity] * 9},
        }
        for label, payload in cases.items():
            with self.subTest(case=label):
                self.assertNotEqual(self.validate(payload), [])


if __name__ == "__main__":
    unittest.main()
