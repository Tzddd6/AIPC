"""HTTP end-to-end tests using real connector subprocesses and temporary SQLite."""

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from starlette.testclient import TestClient

from app import app, ROOT, VALIDATOR


BODY = "这是一条供验收使用的模拟回复。"


class ConsoleTestCase(TestCase):
    connector_config = ""

    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {
            "AIPC_STORE": str(Path(workspace) / "state.db"),
            "AIPC_CONNECTOR_CONFIG": self.connector_config,
        }))
        self.console_lifespan = self.enterContext(ExitStack())
        self.start_console()

    def start_console(self):
        self.console_lifespan.close()
        self.client = self.console_lifespan.enter_context(TestClient(app, base_url="http://localhost"))

    def action(self, name, expected=200, **values):
        response = self.client.post("/api/action", json={"action": name, **values})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def state(self, **params):
        return self.client.get("/api/state", params=params).json()

    def preview(self, channel="thread", **params):
        return self.client.get("/api/preview", params={"channel": channel, **params}).json()


class AccountConsoleTest(ConsoleTestCase):
    def test_platform_policy_persists_and_does_not_promote_on_relaxation(self):
        initial = self.state()
        forum = self.state(platform="open-forum")
        policy = {**initial["admission_policy"], "max_level": "L0", "hide_pending": True, "max_grant_seconds": 900}
        post_id = initial["posts"][0]["id"]
        self.action("read", recipient="demo-model")
        self.action("set_platform_policy", policy=policy, previous_version=initial["policy_version"])
        self.start_console()
        current = self.state()
        self.assertEqual(current["admission_policy"], policy)
        self.assertEqual(current["deliveries"][0]["deletion_reason"], "grant_revoked")
        self.assertEqual(current["grant_durations"], [60, 900])
        self.assertEqual(self.state(platform="open-forum")["grant"], forum["grant"])
        self.assertEqual(self.state(platform="discourse")["autonomy_level"], "L2")
        self.action("authorize", duration_seconds=900)
        self.action("save_draft", 403, body=BODY)
        self.action("report", post_id=post_id, reason="spam")
        self.assertNotIn(post_id, {p["id"] for p in self.preview()["posts"]})
        self.action("dismiss_report", post_id=post_id)
        self.assertIn(post_id, {p["id"] for p in self.preview()["posts"]})
        self.action("set_platform_policy", policy=initial["admission_policy"], previous_version=current["policy_version"])
        self.action("authorize")
        self.assertEqual(self.state()["autonomy_level"], "L0")

    def test_report_appeal_and_restore_respect_viewer_choice(self):
        state = self.state()
        post = state["posts"][0]
        post_id = post["id"]
        other = state["accounts"][1]["id"]
        self.action("report", post_id=post_id, reason="spam")
        self.action("report", 403, post_id=post_id, reason="spam")
        self.assertIn(post_id, {p["id"] for p in self.preview()["posts"]})
        page = self.action("list_comments", recipient="demo-model", page_size=5)
        self.assertIn(post_id, {c["comment_id"] for c in page["comments"]})
        self.action("hide_reported", post_id=post_id)
        self.action("appeal", 403, account_id=other, post_id=post_id)
        self.action("appeal", account_id=post["account_id"], post_id=post_id)
        self.start_console()
        self.assertEqual(self.state()["reports"][post_id]["status"], "appealed")
        self.assertNotIn(post_id, {p["id"] for p in self.preview()["posts"]})
        page = self.action("list_comments", recipient="demo-model", page_size=5)
        self.assertNotIn(post_id, {c["comment_id"] for c in page["comments"]})
        self.action("set_viewer", viewer="hide_all_ai")
        self.action("restore_post", post_id=post_id)
        self.assertFalse(self.preview()["posts"])
        self.action("set_viewer", viewer="show")
        self.assertIn(post_id, {p["id"] for p in self.preview()["posts"]})
        self.action("uphold_report", 403, post_id=post_id)
        self.assertFalse(self.state(platform="discourse")["reports"])

    def test_review_final_removal_and_dismissal(self):
        first, second = self.state()["posts"][:2]
        for post in (first, second):
            self.action("report", post_id=post["id"], reason="misleading")
        self.action("dismiss_report", post_id=first["id"])
        post_id = second["id"]
        self.action("hide_reported", post_id=post_id)
        self.action("appeal", post_id=post_id, account_id=second["account_id"])
        self.action("uphold_report", post_id=post_id)
        self.action("restore_post", 404, post_id=post_id)
        state = self.state()
        self.assertEqual(state["reports"][first["id"]]["status"], "dismissed")
        self.assertIsNone(next(p["body"] for p in state["posts"] if p["id"] == post_id))
        self.assertEqual([e.get("content_id") for e in state["events"] if e["action"] == "uphold_report"], [post_id])
        self.assertNotIn(second["body"], str(state["events"]))

    def test_identity_and_autonomy_are_account_scoped(self):
        for platform in ("bilibili", "open-forum", "discourse"):
            state = self.state(platform=platform)
            other = state["accounts"][1]
            params = {"platform": platform, "account": other["id"]}
            identity = self.client.get("/api/identity", params=params).json()
            self.assertEqual(identity["account_id"], other["id"])
            self.assertEqual(identity["model_provider"], other["model_provider"])
            self.assertEqual(identity["verification"], "verified_demo")
            self.assertEqual(identity["level"], "L2")
            self.assertTrue(identity["target_admitted"])
            self.assertFalse({"draft", "drafts", "token", "grant", "events", "deliveries"} & identity.keys())
            grant = self.state(**params)["grant"]
            self.assertEqual(identity["resources"], grant["resources"])
            self.assertEqual(identity["data_uses"], grant["data_uses"])
            command = {"platform": platform, "account_id": other["id"]}
            self.action("set_autonomy", level="L0", previous_level="L2", grant_id=grant["id"], **command)
            self.action("save_draft", 403, body=BODY, **command)
            self.action("read", recipient="demo-model", **command)
            self.assertEqual(self.state(platform=platform)["autonomy_level"], "L2")
            self.action("revoke", **command)
            revoked = self.client.get("/api/identity", params=params).json()
            self.assertEqual(revoked["status"], "revoked")
            self.assertFalse(revoked["target_admitted"])
            self.action("authorize", **command)
            self.action("set_autonomy", 403, level="L2", previous_level="L0", grant_id=grant["id"], **command)
        self.start_console()
        self.assertEqual(self.state(**params)["autonomy_level"], "L0")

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

    def test_default_platforms_keep_separate_drafts_and_filters(self):
        initial = self.state()
        platforms = [item["id"] for item in initial["platforms"]]
        self.assertEqual(initial["platform"]["id"], "bilibili")
        self.assertEqual(platforms[:3], ["bilibili", "open-forum", "discourse"])
        for platform in platforms:
            self.action("save_draft", platform=platform, body=f"Draft for {platform}")
        self.action("set_viewer", platform="discourse", viewer="hide_all_ai")
        self.start_console()
        for platform in platforms:
            with self.subTest(platform=platform):
                state = self.state(platform=platform)
                self.assertEqual(state["platform"]["id"], platform)
                self.assertTrue(state["skill_verified"])
                self.assertEqual(state["draft"], f"Draft for {platform}")
                self.assertEqual(state["viewer"]["preference"], "hide_all_ai" if platform == "discourse" else "show")

    def test_three_views_and_data_receipts(self):
        open_forum = {"platform": "open-forum"}
        initial = self.state(**open_forum)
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
        self.start_console()
        data = self.state()
        self.assertEqual(data["grant"]["status"], "revoked")
        self.assertEqual(data["viewer"]["preference"], "hide_this_ai")
        self.assertIsNotNone(data["posts"][0]["body"])

    def test_bilibili_dual_ai_filters_persist_and_restore_independently_after_restart(self):
        bilibili = {"platform": "bilibili"}
        original = self.preview(**bilibili)
        self.assertTrue(original["visible"])
        self.assertTrue(original["work"]["contains_ai_generated_content"])
        self.assertTrue(original["posts"])

        self.action("set_viewer", viewer="hide_all_ai", **bilibili)
        self.action("set_work_filter", enabled=True, **bilibili)
        self.assertEqual(self.preview(**bilibili)["reason"], "viewer_filtered_ai_work")

        self.start_console()
        viewer = self.state(**bilibili)["viewer"]
        self.assertEqual(viewer["preference"], "hide_all_ai")
        self.assertTrue(viewer["hide_ai_generated_works"])
        hidden = self.preview(**bilibili)
        self.assertEqual(hidden["reason"], "viewer_filtered_ai_work")
        self.assertIsNone(hidden["work"])
        self.assertEqual(hidden["posts"], [])

        self.action("set_work_filter", enabled=False, **bilibili)
        author_filter_only = self.preview(**bilibili)
        self.assertEqual(author_filter_only["work"], original["work"])
        self.assertEqual(author_filter_only["reason"], "viewer_filtered_ai")
        self.assertEqual(author_filter_only["posts"], [])

        self.action("set_viewer", viewer="show", **bilibili)
        self.assertEqual(self.preview(**bilibili), original)

    def test_ai_filter_preferences_are_isolated_between_platforms(self):
        bilibili = {"platform": "bilibili"}
        open_forum = {"platform": "open-forum"}
        forum_viewer = self.state(**open_forum)["viewer"]
        forum_preview = self.preview(**open_forum)
        self.assertTrue(forum_preview["visible"])

        self.action("set_viewer", viewer="hide_all_ai", **bilibili)
        self.action("set_work_filter", enabled=True, **bilibili)
        bilibili_viewer = self.state(**bilibili)["viewer"]
        bilibili_preview = self.preview(**bilibili)
        self.assertEqual(bilibili_preview["reason"], "viewer_filtered_ai_work")
        self.assertEqual(self.state(**open_forum)["viewer"], forum_viewer)
        self.assertEqual(self.preview(**open_forum), forum_preview)

        self.action("set_viewer", viewer="hide_this_ai", **open_forum)
        forum_filtered = self.preview(**open_forum)
        self.assertTrue(forum_filtered["visible"])
        self.assertLess(len(forum_filtered["posts"]), len(forum_preview["posts"]))
        self.assertEqual(self.state(**bilibili)["viewer"], bilibili_viewer)
        self.assertEqual(self.preview(**bilibili), bilibili_preview)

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


class DiscourseConsoleTest(ConsoleTestCase):
    connector_config = str(ROOT / "pilots" / "discourse" / "connector" / "connector.json")

    def test_custom_connector_reads_nested_comments_and_requires_approval(self):
        initial = self.state()
        self.assertEqual([item["id"] for item in initial["platforms"]], ["discourse"])
        self.assertTrue(initial["connector_connected"])
        self.assertTrue(initial["skill_verified"])
        self.assertEqual(len(initial["accounts"]), 2)
        self.assertEqual(initial["target_id"], "discourse-topic-431")

        first = self.action("list_comments", recipient="demo-model", page_size=3)
        self.assertTrue(first["next_cursor"])
        second = self.action("list_comments", recipient="demo-model", page_size=3, cursor=first["next_cursor"])
        self.assertTrue(second["comments"])
        first_ids = {comment["comment_id"] for comment in first["comments"]}
        self.assertTrue(first_ids.isdisjoint(comment["comment_id"] for comment in second["comments"]))
        for page in (first, second):
            VALIDATOR.validate(page)

        nested_id = "discourse-topic-431-post-5"
        page = first if nested_id in first_ids else second
        nested = next(reply for reply in page["comments"] if reply["comment_id"] == nested_id)
        self.assertEqual(nested["parent_id"], "discourse-topic-431-post-4")
        draft_id = self.action("create_draft", body=BODY, parent_id=nested_id, delivery_id=page["delivery"]["id"])["draft_id"]
        state = self.state()
        draft = state["drafts"][0]
        self.assertEqual(draft["id"], draft_id)
        version = state["target"]["version"]
        request = {"draft_id": draft_id, "operation_id": draft_id, "body": BODY, "parent_id": nested_id,
                   "target_version": version}
        denied = self.action("preview_publish", 403, **request)
        self.assertEqual(denied["code"], "approval_required")
        self.action("approve", draft_id=draft_id, draft_revision=draft["revision"], target_version=version)
        post_id = self.action("publish", **request)["post_id"]
        published = next(post for post in self.state()["posts"] if post["id"] == post_id)
        self.assertEqual(published["parent_id"], nested_id)
        self.assertIn(post_id, {post["id"] for post in self.preview()["posts"]})

        denied = self.action("list_comments", 403, recipient="unlisted-recipient")
        self.assertEqual(denied["reason"], "data_use_denied")
