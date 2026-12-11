import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from aipc_core import Engine, Problem
from aipc_core.auth import LocalSigner
from aipc_core.constraints.rate_limit import COMMENT_LIMITS, enforce_comment_quota
from aipc_core.governance.delivery import work_visibility
from aipc_core.store import SQLiteStore
from aipc_core.validation import ROOT, VALIDATORS
from pilots.bilibili.connector.sources import OfficialSandboxBilibiliSource


BILIBILI = ROOT / "pilots" / "bilibili" / "connector"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class SandboxSourceTest(TestCase):
    def test_projection_joins_title_by_archive_id_and_defaults_visibility_to_unknown(self):
        source = OfficialSandboxBilibiliSource()
        detail = read_json(BILIBILI / "fixtures" / "archive-detail.json")
        listing = read_json(BILIBILI / "fixtures" / "archive-list.json")
        self.assertFalse(source.enabled)
        self.assertEqual(source.archive_metadata(detail, listing=listing, now=10), {
            "id": "fictional-video-001", "title": "获准查看的虚构稿件", "section_id": 201,
            "published_at": "2026-12-11T02:00:00Z", "visibility": "unknown",
        })
        self.assertIsNone(source.archive_metadata(detail, now=10)["title"])

    def test_maps_upstream_problems_without_copying_response_text(self):
        source = OfficialSandboxBilibiliSource()
        for code, status in ((127001, 401), (127007, 403), (127011, 403), (127306, 429), (99999, 503)):
            with self.subTest(code=code), self.assertRaises(Problem) as problem:
                source.archive_metadata({"code": code, "message": "private-upstream-text"}, now=100, retry_after=7)
            self.assertEqual(problem.exception.status, status)
            self.assertNotIn("private-upstream-text", json.dumps(problem.exception.document()))
            if status == 429:
                self.assertEqual(problem.exception.details["retry_at"], 107)
                self.assertEqual(problem.exception.headers["Retry-After"], "7")


class CommunityTest(TestCase):
    def setUp(self):
        db = Path(self.enterContext(TemporaryDirectory())) / "simulation.db"
        self.now = 1800000000
        self.store = SQLiteStore(db)
        self.profile = read_json(BILIBILI / "profile.json")
        self.targets = read_json(BILIBILI / "targets.json")
        self.engine = self.connector()
        self.signer = LocalSigner()
        self.grant = self.engine.execute("aipc_snapshot")["grant"]
        self.token = self.engine.execute("aipc_issue_token", {"grant_id": self.grant["id"],
                                        "public_key": self.signer.public_key})["token"]
        self.target = self.profile["target"]
        self.read = {"target_id": self.target["id"], "recipient": "short-retention-model", "purpose": "task_execution"}

    def connector(self):
        return Engine(self.profile, self.targets, self.store, clock=lambda: self.now)

    def manage(self, action, **fields):
        return self.engine.execute("aipc_manage", {"action": action, **fields})

    def call(self, action, args, engine=None):
        proof = self.signer.sign("bilibili", action, self.token, args, now=self.now)
        return (engine or self.engine).execute(action, args, proof)

    def test_comment_pages_share_budget_and_minimize_external_text(self):
        action = "aipc_list_comments"
        second = self.connector()
        first_page = self.call(action, self.read)
        next_page = self.call(action, {**self.read, "cursor": first_page["next_cursor"]}, second)
        VALIDATORS["0.2"].validate(first_page)
        self.assertEqual(first_page["content_trust"], "untrusted_community_text")
        self.assertTrue({row["comment_id"] for row in first_page["comments"]}.isdisjoint(
            row["comment_id"] for row in next_page["comments"]))
        self.assertTrue(all(set(row) == {"comment_id", "parent_id", "author_type", "summary", "created_at"}
                            for row in next_page["comments"]))
        with self.assertRaises(Problem) as size:
            self.call(action, {**self.read, "page_size": 6})
        self.assertEqual(size.exception.details["max_page_size"], 5)
        with self.assertRaises(Problem) as recipient:
            self.call(action, {**self.read, "recipient": "not-on-allowlist"})
        self.assertEqual(recipient.exception.details["reason"], "data_use_denied")
        for _ in range(3):
            self.call(action, self.read)
        with self.assertRaises(Problem) as quota:
            self.call(action, self.read, second)
        self.assertEqual(quota.exception.details["blocked_windows"], ["comment-pages", "comment-items"])
        self.assertEqual(quota.exception.details["retry_at"], self.now + 60)
        self.now += 60
        self.assertTrue(self.call(action, self.read, second)["comments"])
        target = self.call("aipc_read_target", {**self.read, "data_category": "public_thread_text"})["target"]
        self.assertIn("未授权接收方", target["body"])
        self.assertEqual(target["content_trust"], "untrusted_community_text")
        with self.assertRaisesRegex(Problem, "approval_required"):
            self.call("aipc_publish", {"target_id": target["id"], "target_version": target["version"],
                                       "body": target["body"], "operation_id": "unapproved-operation"})

    def test_draft_revision_human_parent_replay_and_audit(self):
        page = self.call("aipc_list_comments", {**self.read, "page_size": 5})
        parent = next(row["comment_id"] for row in page["comments"] if row["author_type"] == "human" and row["parent_id"])
        delivery_id = page["delivery"]["id"]
        draft_id = self.manage("create_draft", body="排队回复", parent_id=parent, delivery_id=delivery_id)["draft_id"]
        second = self.manage("create_draft", body="独立草稿")["draft_id"]
        self.manage("approve", draft_id=draft_id, draft_revision=1, target_version=self.target["version"])
        self.manage("edit_draft", draft_id=draft_id, body="修改后的排队回复", parent_id=parent)
        with self.assertRaises(Problem) as stale:
            self.manage("approve", draft_id=draft_id, draft_revision=1, target_version=self.target["version"])
        self.assertEqual(stale.exception.details["reason"], "draft_changed")
        state = self.engine.execute("aipc_snapshot")
        self.assertEqual([item["id"] for item in state["drafts"]], [draft_id, second])
        VALIDATORS["0.2"].validate(state["drafts"][0])
        self.assertIsNone(state["drafts"][0]["approval"])
        self.manage("cancel_draft", draft_id=second)
        self.manage("approve", draft_id=draft_id, draft_revision=2, target_version=self.target["version"])
        args = {"target_id": self.target["id"], "target_version": self.target["version"], "body": "修改后的排队回复",
                "parent_id": parent, "operation_id": draft_id, "draft_id": draft_id}
        post_id = self.call("aipc_publish", args)["post_id"]
        self.assertTrue(self.call("aipc_publish", args)["replayed"])
        self.manage("remove", post_id=post_id)
        self.now += 1
        self.engine.execute("aipc_record_data_deletion", {"delivery_id": delivery_id, "recipient": self.read["recipient"]})
        trace = self.engine.execute("aipc_query_audit", {"operation_id": draft_id})["events"]
        self.assertEqual(trace, self.engine.execute("aipc_query_audit", {"delivery_id": delivery_id})["events"])
        self.assertTrue({"comments_listed", "approve", "publish", "remove", "data_deleted"} <= {row["action"] for row in trace})
        self.assertNotIn("修改后的排队回复", json.dumps(trace, ensure_ascii=False))
        for row in trace:
            VALIDATORS["0.2"].validate(row)

    def test_target_and_platform_changes_recheck_existing_approval(self):
        args = {"target_id": self.target["id"], "target_version": self.target["version"], "body": "批准过的回复", "operation_id": "old-op"}
        self.manage("approve", **args)
        second = self.connector()
        for status in ("self_only", "comments_disabled", "selected_comments"):
            self.manage("set_target_state", target_state=status)
            for tool, fields in (("aipc_publish", args), ("aipc_list_comments", self.read),
                                 ("aipc_read_target", {**self.read, "data_category": "public_thread_text"})):
                with self.assertRaises(Problem) as blocked:
                    self.call(tool, fields, second)
                self.assertEqual(blocked.exception.details, {"reason": f"target_{status}", "level": "target"})
        self.manage("set_selected_comments_approval", enabled=True)
        selected = self.call("aipc_list_comments", {**self.read, "page_size": 5})["comments"]
        self.assertEqual({row["comment_id"] for row in selected}, {"demo-human-001", "demo-human-002"})
        self.manage("set_target_state", target_state="public")
        with self.assertRaisesRegex(Problem, "approval_required"):
            self.call("aipc_publish", args, second)
        self.manage("set_admission", enabled=False)
        with self.assertRaises(Problem) as target:
            self.call("aipc_list_comments", self.read)
        self.assertEqual(target.exception.details["reason"], "community_closed")
        self.manage("pause")
        with self.assertRaises(Problem) as account:
            self.call("aipc_list_comments", self.read)
        self.assertEqual(account.exception.details["level"], "account")
        self.manage("set_platform_admission", enabled=False)
        with self.assertRaises(Problem) as platform:
            self.call("aipc_list_comments", self.read)
        self.assertEqual(platform.exception.details["level"], "platform")


class CommunityPolicyTest(TestCase):
    def test_weighted_item_limit_can_clear_after_page_limit(self):
        reads = [{"account_id": "ai", "at": 97, "items": 2, "pages": 1},
                 {"account_id": "ai", "at": 98, "items": 5, "pages": 1},
                 {"account_id": "other-ai", "at": 99, "items": 5, "pages": 1}]
        limits = {**COMMENT_LIMITS, "max_pages": 2, "max_items": 8}
        with self.assertRaises(Problem) as result:
            enforce_comment_quota(reads, "ai", 5, limits, 100)
        self.assertEqual(result.exception.details["limit_id"], "comment-items")
        self.assertEqual(result.exception.details["retry_at"], 158)

    def test_independent_filters_cover_four_author_and_work_combinations(self):
        for ai_author in (False, True):
            for ai_work in (False, True):
                target = {"public": True, "author_type": "ai" if ai_author else "human",
                          "contains_ai_generated_content": ai_work, "account_id": "mock-ai"}
                for hide_author, hide_work in ((False, False), (True, False), (False, True), (True, True)):
                    viewer = {"preference": "hide_all_ai" if hide_author else "show", "hide_ai_generated_works": hide_work}
                    with self.subTest(target=target, viewer=viewer):
                        self.assertEqual(work_visibility(target, viewer) is not None,
                                         (hide_author and ai_author) or (hide_work and ai_work))
