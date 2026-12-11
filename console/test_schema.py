from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class ProtocolSchemaTest(TestCase):
    def test_v01_schema_and_existing_samples(self):
        schema = load("schemas/aipc-v0.1.schema.json")
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        validator.validate(load("examples/forum/profile.json"))
        grant = load("examples/forum/grant.json")
        validator.validate(grant)
        grant["expires_at"] = "2026-13-12T01:00:00Z"
        self.assertFalse(validator.is_valid(grant))

    def test_v02_schema_and_governance_examples(self):
        schema = load("schemas/aipc-v0.2.schema.json")
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        profile = load("pilots/bilibili/connector/profile.json")
        validator.validate(profile)
        for section, field, value in [
            ("rate_limits", "window_seconds", 0),
            ("approval", "bind", ["grant_id"]),
            ("delivery", "allowed_channels", ["unknown"]),
            ("retention", "audit_on_remove", "keep_body"),
        ]:
            with self.subTest(section=section):
                candidate = deepcopy(profile)
                rule = candidate["governance"][section]
                (rule[0] if isinstance(rule, list) else rule)[field] = value
                self.assertFalse(validator.is_valid(candidate))
        removed = {"kind": "content_record", "id": "reply", "target_id": "thread", "body": None, "created_at": 1, "removed_at": 2}
        validator.validate(removed)
        self.assertFalse(validator.is_valid({**removed, "body": "removed body leaked"}))
        self.assertFalse(validator.is_valid({"kind": "audit_record", "action": "remove", "at": 2, "label": "removed", "body": "body"}))
