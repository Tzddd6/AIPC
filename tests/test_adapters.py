from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase

from starlette.testclient import TestClient

from aipc_core.adapters import connect, http_app
from aipc_core.auth import LocalSigner
from aipc_core import Engine
from aipc_core.registry import registered_manifests
from aipc_core.store import SQLiteStore
from aipc_core.validation import ROOT, VALIDATORS
from tests.test_core import profile_and_targets


class StdioTest(IsolatedAsyncioTestCase):
    async def test_registered_manifests_and_signed_read(self):
        for manifest in registered_manifests():
            platform = manifest.parent.parent.name
            with self.subTest(platform=platform), TemporaryDirectory() as temporary:
                async with connect(manifest, Path(temporary) / "test.db") as connector:
                    status = await connector.call("aipc_get_status")
                    VALIDATORS["0.2"].validate(status)
                    self.assertEqual(status["platform"]["id"], platform)
                    self.assertGreaterEqual(len(status["accounts"]), 2)
                    before = await connector.call("aipc_snapshot")
                    signer = LocalSigner()
                    issued = await connector.call("aipc_issue_token", {
                        "account_id": before["account"]["id"], "grant_id": before["grant"]["id"],
                        "public_key": signer.public_key,
                    })
                    rule = status["data_uses"][0]
                    body = {"target_id": status["target"]["id"], **{key: rule[key] for key in ("data_category", "recipient", "purpose")}}
                    auth = signer.sign(platform, "aipc_read_target", issued["token"], body)
                    delivered = await connector.call("aipc_read_target", body, auth)
                    VALIDATORS["0.2"].validate(delivered["delivery"])

    async def test_legacy_bilibili_preview_still_works(self):
        with TemporaryDirectory() as temporary:
            manifest = ROOT / "pilots/bilibili/connector/connector.json"
            async with connect(manifest, Path(temporary) / "test.db") as connector:
                old = (await connector.stdio.call_tool("aipc_status", {})).structured_content
                usage = {row["id"]: 0 for row in old["governance"]["rate_limits"]}
                self.assertEqual(len(usage), 3)
                result = await connector.stdio.call_tool("aipc_preview_publish", {
                    "target_id": old["target"]["id"], "target_version": old["target"]["version"],
                    "grant_status": "active", "approved": True, "usage": usage,
                })
                self.assertTrue(result.structured_content["allowed"])


class LoopbackHTTPTest(TestCase):
    def test_problem_type_and_retry_after(self):
        profile, targets = profile_and_targets()
        with TemporaryDirectory() as temporary:
            engine = Engine(profile, targets, SQLiteStore(Path(temporary) / "test.db"), read_limit=1)
            client = TestClient(http_app(engine), base_url="http://localhost")
            grant = engine.execute("aipc_snapshot")["grant"]
            signer = LocalSigner()
            token = engine.execute("aipc_issue_token", {"grant_id": grant["id"], "public_key": signer.public_key})["token"]
            name = "aipc_read_target"
            arguments = {"target_id": targets[0]["id"], "data_category": "public_thread_text", "recipient": "mock-model", "purpose": "task_execution"}
            for expected in (200, 429):
                auth = signer.sign("bilibili", name, token, arguments)
                response = client.post(f"/aipc/{name}", json={"arguments": arguments, "authorization": auth})
                self.assertEqual(response.status_code, expected)
            self.assertEqual(response.headers["content-type"], "application/problem+json")
            self.assertEqual(response.json()["code"], "rate_limited")
            self.assertEqual(response.headers["retry-after"], "60")

    def test_conformance_scope_isolation_and_cleanup(self):
        profile, targets = profile_and_targets()
        with TemporaryDirectory() as temporary:
            engine = Engine(profile, targets, SQLiteStore(Path(temporary) / "db"))
            client = TestClient(http_app(engine), base_url="http://localhost")
            scoped = {"x-aipc-test-scope": "conformance-" + "a" * 32}
            manage, snapshot = "/aipc/aipc_manage", "/aipc/aipc_snapshot"
            self.assertEqual(client.delete("/aipc/test-scope").status_code, 400)
            self.assertEqual(client.post(manage, json={"arguments": {"action": "revoke"}}, headers=scoped).status_code, 200)
            self.assertEqual(client.post(snapshot, json={}, headers=scoped).json()["grant"]["status"], "revoked")
            self.assertEqual(client.post(snapshot, json={}).json()["grant"]["status"], "active")
            self.assertEqual(client.delete("/aipc/test-scope", headers=scoped).status_code, 200)
            self.assertEqual(client.post(snapshot, json={}, headers=scoped).json()["grant"]["status"], "active")
