"""Exercise the local HTTP app and real MCP subprocess with isolated state."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from uuid import uuid4

from starlette.testclient import TestClient

from app import app, DEFAULT_CONFIG, VALIDATOR


BODY = "这是一条供验收使用的模拟回复。"


class AccountConsoleTest(TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.state_path = Path(workspace) / "state.json"
        self.enterContext(patch.dict("os.environ", {
            "AIPC_DEMO_STATE": str(self.state_path),
            "AIPC_CONNECTOR_CONFIG": str(DEFAULT_CONFIG),
        }))
        self.client = self.enterContext(TestClient(app, base_url="http://localhost"))

    def action(self, name, expected=200, **values):
        response = self.client.post("/api/action", json={"action": name, **values})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def state(self):
        return self.client.get("/api/state").json()

    def preview(self, channel="thread"):
        return self.client.get("/api/preview", params={"channel": channel}).json()

    def test_approval_is_bound_to_exact_body_and_publication_is_idempotent(self):
        self.assertTrue(self.state()["connector_connected"])
        operation_id = str(uuid4())
        self.action("approve", body=BODY)
        denied = self.action("publish", 403, body=BODY + "改动", operation_id=operation_id)
        self.assertEqual(denied["error"], "approval_required")
        posted = self.action("publish", body=BODY, operation_id=operation_id)
        self.assertEqual(self.action("publish", body=BODY, operation_id=operation_id), {**posted, "replayed": True})
        self.assertEqual([post["body"] for post in self.preview()["posts"]].count(BODY), 1)
        self.assertEqual([row["used"] for row in self.state()["quotas"]], [1, 1, 1])

        self.action("approve", body="另一条回复")
        denied = self.action("publish", 429, body="另一条回复", operation_id=str(uuid4()))
        self.assertEqual(denied["limit_id"], "account_per_10_minutes")
        self.action("remove", post_id=posted["post_id"])
        self.assertEqual(self.state()["quotas"][0]["used"], 1)
        stored = json.loads(self.state_path.read_text(encoding="utf-8"))
        for record in stored["posts"] + stored["events"] + [stored["approval"]]:
            VALIDATOR.validate(record)
        self.assertEqual(stored["events"][0]["content_id"], posted["post_id"])

    def test_revoke_invalidates_approval_and_preserves_previously_published_content(self):
        original = self.state()["grant"]["id"]
        self.action("approve", body=BODY)
        self.action("revoke")
        revoked = self.state()
        self.assertEqual(revoked["grant"]["status"], "revoked")
        self.assertIsNone(revoked["target"])
        self.assertIsNone(revoked["approval"])
        self.assertEqual(self.action("publish", 403, body=BODY, operation_id=str(uuid4()))["error"], "grant_not_active")
        self.assertTrue(self.preview()["visible"])
        self.action("authorize")
        self.assertNotEqual(self.state()["grant"]["id"], original)
        self.assertIsNone(self.state()["approval"])

    def test_disabled_channels_and_filters_return_no_reply_text(self):
        for channel in ("recommendation", "notification", "search"):
            self.assertEqual(self.preview(channel), {"visible": False, "reason": "channel_disabled", "posts": []})
        for viewer in ("hide_this_ai", "hide_all_ai"):
            self.action("set_viewer", viewer=viewer)
            self.assertEqual(self.preview(), {"visible": False, "reason": "viewer_filtered_ai", "posts": []})
        self.action("set_viewer", viewer="show")
        sample = self.preview()["posts"][0]
        self.assertEqual(sample["author_type"], "ai")
        self.action("remove", post_id=sample["id"])
        self.assertEqual(self.preview(), {"visible": False, "reason": "content_not_published", "posts": []})
        self.assertIsNone(self.state()["posts"][0]["body"])

    def test_state_survives_startup(self):
        self.action("set_viewer", viewer="hide_this_ai")
        self.action("revoke")
        with TestClient(app, base_url="http://localhost") as restarted:
            data = restarted.get("/api/state").json()
            self.assertEqual(data["grant"]["status"], "revoked")
            self.assertEqual(data["viewer"], "hide_this_ai")
            self.assertIsNotNone(data["posts"][0]["body"])


class ConnectorConfigurationTest(TestCase):
    def test_alternate_connector_uses_only_standard_tools(self):
        fixture = Path(__file__).with_name("fixtures") / "alternate_connector.py"
        with TemporaryDirectory() as workspace:
            directory = Path(workspace)
            config = directory / "connector.json"
            config.write_text(json.dumps({"args": ["-B", str(fixture), str(directory / "target-version")]}), encoding="utf-8")
            with patch.dict("os.environ", {"AIPC_CONNECTOR_CONFIG": str(config), "AIPC_DEMO_STATE": str(directory / "state.json")}):
                with TestClient(app, base_url="http://localhost") as client:
                    data = client.get("/api/state").json()
                    self.assertEqual(data["platform"]["id"], "example-forum")
                    self.assertEqual(data["target"]["id"], "example-thread")
                    self.assertEqual([window["id"] for window in data["quotas"]], ["forum-hour"])
                    self.assertTrue(client.get("/api/preview?channel=search").json()["visible"])
                    self.assertEqual(client.post("/api/action", json={"action": "approve", "body": BODY}).status_code, 200)
                    (directory / "target-version").write_text("v2", encoding="utf-8")
                    attempt = {"action": "publish", "body": BODY, "operation_id": str(uuid4())}
                    rejected = client.post("/api/action", json=attempt)
                    self.assertEqual(rejected.json()["error"], "approval_required")
                    self.assertEqual(rejected.status_code, 403)
                    self.assertEqual(client.post("/api/action", json={"action": "approve", "body": BODY}).status_code, 200)
                    self.assertEqual(client.post("/api/action", json=attempt).status_code, 200)


if __name__ == "__main__":
    main()
