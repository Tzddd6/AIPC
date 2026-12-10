"""Exercise the local HTTP app and real MCP subprocess with isolated state."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from uuid import uuid4

from starlette.testclient import TestClient

from app import app


BODY = "这是一条供验收使用的模拟回复。"


class AccountConsoleTest(TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {"AIPC_DEMO_STATE": str(Path(workspace) / "state.json")}))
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
        self.assertEqual(denied["limit_scope"], "account_per_10_minutes")
        self.action("remove", post_id=posted["post_id"])
        self.assertEqual(self.state()["quotas"][0]["used"], 1)

    def test_revoke_invalidates_approval_and_preserves_previously_published_content(self):
        original = self.state()["grant"]["id"]
        self.action("approve", body=BODY)
        self.action("revoke")
        revoked = self.state()
        self.assertEqual(revoked["grant"]["status"], "revoked")
        self.assertIsNone(revoked["submission"])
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


if __name__ == "__main__":
    main()
