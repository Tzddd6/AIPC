import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from aipc_core.registry import registered_manifests
from aipc_core.validation import load_manifest
from tools.new_connector import create_connector


class RegistryTest(TestCase):
    def setUp(self):
        self.pilots = Path(self.enterContext(TemporaryDirectory()))
        self.registry = self.pilots / "registry.json"

    def register(self, names):
        self.registry.write_text(json.dumps(names), encoding="utf-8")
        return registered_manifests(self.pilots)

    def test_only_registered_pilots_load_in_declared_order(self):
        first = create_connector("garden-club", self.pilots)
        second = create_connector("other-forum", self.pilots)
        self.assertEqual(self.register(["garden-club"]), (first,))
        self.assertEqual(self.register(["other-forum", "garden-club"]), (second, first))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.register(["garden-club", "garden-club"])
        with self.assertRaises(FileExistsError):
            create_connector("garden-club", self.pilots)
        self.assertEqual(load_manifest(first)["platform_id"], "garden-club")

    def test_reject_invalid_ids_and_empty_registry(self):
        for platform in ("../outside", "a/b", "", "Bad ID"):
            with self.subTest(platform=platform), self.assertRaises(ValueError):
                create_connector(platform, self.pilots)
            with self.assertRaises(ValueError):
                self.register([platform])
        for names in ([], {}, "club"):
            with self.assertRaises(ValueError):
                self.register(names)

    def test_reject_mismatched_manifest_and_modified_skill(self):
        path = create_connector("garden-club", self.pilots)
        manifest = load_manifest(path)
        manifest["platform_id"] = "different"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "platform_id"):
            self.register(["garden-club"])
        skill = path.parent / manifest["skill"]["path"]
        skill.write_bytes(skill.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.register(["garden-club"])
