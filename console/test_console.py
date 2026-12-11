"""HTTP end-to-end tests using real connector subprocesses and temporary SQLite."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from starlette.testclient import TestClient

from app import app, VALIDATOR


BODY = "这是一条供验收使用的模拟回复。"


class AccountConsoleTest(TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {
            "AIPC_STORE": str(Path(workspace) / "state.db"),
            "AIPC_CONNECTOR_CONFIG": "",
        }))
        self.client = self.enterContext(TestClient(app, base_url="http://localhost"))

    def action(self, name, expected=200, **values):
        response = self.client.post("/api/action", json={"action": name, **values})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def state(self, **params):
        return self.client.get("/api/state", params=params).json()

    def preview(self, channel="thread", **params):
        return self.client.get("/api/preview", params={"channel": channel, **params}).json()

    def test_approval_body_idempotency_and_retained_usage(self):
        self.assertTrue(self.state()["skill_verified"])
        operation_id = str(uuid4())
        self.action("approve", body=BODY, operation_id=operation_id)
        approval = self.state()["approval"]
        VALIDATOR.validate(approval)
        self.assertEqual(approval["operation_id"], operation_id)
        denied = self.action("publish", 403, body=BODY + "改动", operation_id=operation_id)
        self.assertEqual(denied["code"], "approval_required")
        posted = self.action("publish", body=BODY, operation_id=operation_id)
        replay = self.action("publish", body=BODY, operation_id=operation_id)
        self.assertEqual(replay["post_id"], posted["post_id"])
        self.assertTrue(replay["replayed"])
        self.assertEqual([post["body"] for post in self.preview()["posts"]].count(BODY), 1)

        request = {"body": "另一条回复", "operation_id": str(uuid4())}
        self.action("approve", **request)
        response = self.client.post("/api/action", json={"action": "publish", **request})
        self.assertEqual(response.status_code, 429)
        self.assertIn("account_per_10_minutes", response.json()["blocked_windows"])
        self.assertIn("retry-after", response.headers)
        self.action("remove", post_id=posted["post_id"])
        state = self.state()
        self.assertTrue(all(row["used"] == 1 for row in state["quotas"]))
        self.assertEqual(state["events"][0]["content_id"], posted["post_id"])
        self.assertIsNone(state["posts"][0]["body"])

    def test_pause_revoke_reauthorize_and_keep_history(self):
        original = self.state()["grant"]["id"]
        issued = self.action("issue_token")
        self.assertNotIn("token", issued)
        self.action("pause")
        self.assertEqual(self.state()["grant"]["status"], "paused")
        self.action("resume")
        self.action("approve", body=BODY, operation_id="revoke-op")
        self.action("revoke")
        self.assertIsNone(self.state()["target"])
        self.assertIsNone(self.state()["approval"])
        self.action("publish", 403, operation_id="revoke-op", body=BODY)
        self.assertEqual(self.preview()["posts"][0]["author_type"], "ai")
        self.action("authorize")
        self.assertNotEqual(self.state()["grant"]["id"], original)
        self.assertIsNone(self.state()["approval"])

    def test_primary_draft_saves_reply_target_and_invalidates_approval_on_change(self):
        initial_parent = "demo-human-001"
        self.action("save_draft", body=BODY, parent_id=initial_parent)
        self.assertEqual(self.state()["draft_parent_id"], initial_parent)
        self.action("approve", body=BODY, parent_id=initial_parent, operation_id="approved-parent")

        self.action("save_draft", body=BODY)
        saved = self.state()
        self.assertEqual(saved["draft_parent_id"], initial_parent)
        self.assertEqual(saved["approval"]["parent_id"], initial_parent)

        next_parent = "demo-human-002"
        self.action("save_draft", body=BODY, parent_id=next_parent)
        changed = self.state()
        self.assertEqual(changed["draft"], BODY)
        self.assertEqual(changed["draft_parent_id"], next_parent)
        self.assertIsNone(changed["approval"])

        self.action("approve", body=BODY, parent_id=next_parent, operation_id="new-parent")
        self.action("publish", body=BODY, parent_id=next_parent, operation_id="new-parent")
        self.assertIsNone(self.state()["draft_parent_id"])

    def test_three_views_two_platforms_and_data_receipts(self):
        open_forum = {"platform": "open-forum"}
        initial = self.state(**open_forum)
        self.assertEqual({item["id"] for item in initial["platforms"]}, {"bilibili", "open-forum"})
        self.assertEqual(len(initial["accounts"]), 2)
        self.assertTrue(self.preview("search", **open_forum)["visible"])
        self.assertFalse(self.preview("search")["visible"])
        self.action("set_admission", enabled=False, **open_forum)
        self.assertEqual(self.action("read", 403, recipient="demo-model", **open_forum)["reason"], "community_closed")
        self.action("set_admission", enabled=True, **open_forum)
        self.assertEqual(self.action("read", 403, recipient="unlisted", **open_forum)["reason"], "data_use_denied")
        created = self.action("read", recipient="demo-model", **open_forum)["delivery"]
        self.action("revoke", **open_forum)
        delivery = self.state(**open_forum)["deliveries"][0]
        self.assertEqual(delivery["deletion_reason"], "grant_revoked")
        result = self.action("record_deletion", delivery_id=created["id"], recipient="demo-model", **open_forum)
        VALIDATOR.validate(result["deletion_receipt"])
        self.action("set_viewer", viewer="hide_this_ai", **open_forum)
        self.assertEqual([post["account_id"] for post in self.preview(**open_forum)["posts"]], ["forum-indexer"])
        self.assertTrue(self.preview()["visible"])
        self.action("set_viewer", viewer="hide_all_ai", **open_forum)
        self.assertFalse(self.preview(**open_forum)["visible"])
        self.action("set_viewer", viewer="show", **open_forum)
        self.action("remove", post_id="demo-reply-001", **open_forum)
        self.action("remove", post_id="demo-reply-002", **open_forum)
        self.assertEqual(self.preview(**open_forum)["reason"], "content_not_published")

    def test_persistent_state_after_restart(self):
        self.action("set_viewer", viewer="hide_this_ai")
        self.action("revoke")
        with TestClient(app, base_url="http://localhost") as restarted:
            data = restarted.get("/api/state").json()
            self.assertEqual(data["grant"]["status"], "revoked")
            self.assertEqual(data["viewer"]["preference"], "hide_this_ai")
            self.assertIsNotNone(data["posts"][0]["body"])

    def test_bilibili_queued_reply_filters_and_admission_levels(self):
        page = self.action("list_comments", recipient="demo-model", page_size=1)
        self.assertEqual(page["content_trust"], "untrusted_community_text")
        more = self.action("list_comments", recipient="demo-model", cursor=page["next_cursor"], page_size=4)
        comments = page["comments"] + more["comments"]
        human = next(item for item in comments if item["author_type"] == "human" and item["parent_id"])
        delivery_id = more["delivery"]["id"] if human in more["comments"] else page["delivery"]["id"]
        created = self.action("create_draft", body=BODY, parent_id=human["comment_id"], delivery_id=delivery_id)
        draft_id = created["draft_id"]
        version = self.state()["target"]["version"]
        self.action("approve", draft_id=draft_id, draft_revision=1, target_version=version)
        args = {"draft_id": draft_id, "operation_id": draft_id, "body": BODY,
                "parent_id": human["comment_id"], "target_version": version}
        posted = self.action("publish", **args)
        self.assertTrue(self.action("publish", **args)["replayed"])
        self.action("set_viewer", viewer="hide_all_ai")
        self.assertTrue(self.preview()["work"]["contains_ai_generated_content"])
        self.assertFalse(self.preview()["posts"])
        self.action("set_viewer", viewer="show")
        self.action("set_work_filter", enabled=True)
        self.assertEqual(self.preview()["reason"], "viewer_filtered_ai_work")
        self.action("set_work_filter", enabled=False)
        self.action("remove", post_id=posted["post_id"])
        self.action("set_target_state", target_state="comments_disabled")
        blocked = self.action("list_comments", 403, recipient="demo-model")
        self.assertEqual((blocked["level"], blocked["reason"]), ("target", "target_comments_disabled"))
        self.action("pause")
        self.assertEqual(self.action("list_comments", 403, recipient="demo-model")["level"], "account")
        self.action("set_platform_admission", enabled=False)
        self.assertEqual(self.action("list_comments", 403, recipient="demo-model")["level"], "platform")
        self.action("revoke")
        self.action("record_deletion", delivery_id=delivery_id, recipient="demo-model")
        trace = self.client.get("/api/audit", params={"operation_id": draft_id}).json()["events"]
        self.assertTrue({"comments_listed", "approve", "publish", "remove", "data_deleted"} <= {event["action"] for event in trace})
