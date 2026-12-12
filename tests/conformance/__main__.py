import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import IsolatedAsyncioTestCase, TestLoader, TestSuite, TextTestRunner
from uuid import uuid4

from aipc_core.adapters import connect
from aipc_core.auth import LocalSigner
from aipc_core.errors import Problem
from aipc_core.registry import registered_manifests
from aipc_core.validation import VALIDATORS, load_manifest


class Contract(IsolatedAsyncioTestCase):
    def __init__(self, method, manifest):
        super().__init__(method)
        self.manifest = manifest

    def __str__(self):
        return f"{self.manifest.parent.parent.name}: {self._testMethodName}"

    @asynccontextmanager
    async def session(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "state.db"
            async with connect(self.manifest, path) as first, connect(self.manifest, path) as second:
                status = await first.call("aipc_get_status")
                VALIDATORS["0.2"].validate(status)
                self.assertEqual(status["kind"], "connector_status")
                self.assertEqual(status["platform"]["id"], load_manifest(self.manifest)["platform_id"])
                self.assertEqual((await second.call("aipc_get_status"))["platform"], status["platform"])
                accounts = [entry["id"] for entry in status["accounts"]]
                self.assertGreaterEqual(len(accounts), 2, "Provide at least two simulated AI accounts")
                self.assertEqual(len(set(accounts)), len(accounts), "Account IDs must be unique")
                self.assertEqual(status["account"]["id"], accounts[0], "Put the default account first")
                targets = {status["target"]["id"], *status["test_targets"].values()}
                self.assertEqual(len(targets), 3, "Use distinct authorized, out-of-scope and private targets")
                self.assertTrue(status["data_uses"], "Declare recipients for simulated reads")
                self.assertTrue(status["governance"]["delivery"]["allowed_channels"], "Enable a preview channel")
                yield first, second, status

    async def token(self, client, account=None, ttl=300):
        signer = LocalSigner()
        selected = {"account_id": account} if account else {}
        snapshot = await client.call("aipc_snapshot", selected)
        issued = await client.call("aipc_issue_token", {**selected, "grant_id": snapshot["grant"]["id"],
                                                       "public_key": signer.public_key, "ttl": ttl})
        return signer, issued

    async def signed(self, client, status, credential, action, args):
        signer, issued = credential
        authorization = signer.sign(status["platform"]["id"], action, issued["token"], args)
        return await client.call(action, args, authorization)

    @staticmethod
    def delivery_args(status, rule):
        return {"target_id": status["target"]["id"], **{key: rule[key] for key in ("data_category", "recipient", "purpose")}}

    @staticmethod
    def draft(status, **values):
        return {"target_id": status["target"]["id"], "target_version": status["target"]["version"],
                "body": "Local conformance reply", "operation_id": uuid4().hex, **values}

    @staticmethod
    async def manage(client, action, **values):
        return await client.call("aipc_manage", {"action": action, **values})

    async def test_platform_policy_across_connections(self):
        async with self.session() as (first, second, status):
            if "admission_policy" not in status:
                self.skipTest("Optional admission policy extension")
            token = await self.token(second)
            policy = {**status["admission_policy"], "max_level": "L1", "max_grant_seconds": 60, "channels": []}
            update = dict(previous_version=status["policy_version"], policy=policy)
            await self.manage(first, "set_platform_policy", **update)
            with self.assertRaisesRegex(Problem, "policy_changed"):
                await self.manage(second, "set_platform_policy", **update)
            with self.assertRaisesRegex(Problem, "invalid_token"):
                await self.signed(second, status, token, "aipc_introspect", {})
            current = await second.call("aipc_get_status")
            VALIDATORS["0.2"].validate(current)
            self.assertEqual(current["governance"]["delivery"]["allowed_channels"], [])
            self.assertEqual((await second.call("aipc_preview_delivery", {"channel": "thread"}))["reason"], "channel_disabled")
            for account in status["accounts"]:
                snapshot = await second.call("aipc_snapshot", {"account_id": account["id"]})
                self.assertEqual(snapshot["grant"]["status"], "revoked")
                self.assertEqual(snapshot["autonomy_level"], "L1")
            with self.assertRaisesRegex(Problem, "admission_denied"):
                await self.manage(first, "authorize", duration_seconds=900)
            await self.manage(first, "authorize")
            grant = (await second.call("aipc_snapshot"))["grant"]
            self.assertEqual(grant["expires_at"] - grant["issued_at"], 60)
            with self.assertRaisesRegex(Problem, "admission_denied"):
                await self.manage(second, "set_autonomy", previous_level="L1", level="L2", grant_id=grant["id"])

    async def test_access_proof_replay_policy_and_read_rate(self):
        async with self.session() as (first, second, status):
            token = await self.token(first)
            signed = lambda action, args: self.signed(second, status, token, action, args)
            read = self.delivery_args(status, status["data_uses"][0])
            for target in status["test_targets"].values():
                with self.assertRaisesRegex(Problem, "admission_denied"):
                    await signed("aipc_read_target", {**read, "target_id": target})
            for request in ({**read, "recipient": "unlisted-example"}, {**read, "purpose": "model_training"}):
                with self.assertRaisesRegex(Problem, "admission_denied"):
                    await signed("aipc_read_target", request)
            wrong = LocalSigner().sign(status["platform"]["id"], "aipc_read_target", token[1]["token"], read)
            with self.assertRaisesRegex(Problem, "invalid_token"):
                await second.call("aipc_read_target", read, wrong)
            proof = token[0].sign(status["platform"]["id"], "aipc_introspect", token[1]["token"], {})
            self.assertTrue((await second.call("aipc_introspect", {}, proof))["active"])
            with self.assertRaisesRegex(Problem, "invalid_token"):
                await first.call("aipc_introspect", {}, proof)
            short = await self.token(first, ttl=1)
            await asyncio.sleep(max(0, short[1]["expires_at"] - time()) + 0.05)
            with self.assertRaisesRegex(Problem, "invalid_token"):
                await self.signed(second, status, short, "aipc_introspect", {})
            for index in range(status["read_per_minute"]):
                result = await self.signed((first, second)[index % 2], status, token, "aipc_read_target", read)
                VALIDATORS["0.2"].validate(result["delivery"])
            with self.assertRaisesRegex(Problem, "rate_limited") as limited:
                await signed("aipc_read_target", read)
            self.assertGreater(limited.exception.details["retry_at"], time())
            await self.manage(first, "rotate_policy", policy_version="updated-for-conformance")
            with self.assertRaisesRegex(Problem, "policy_changed"):
                await signed("aipc_introspect", {})

    async def test_approval_idempotency_shared_quota_and_ai_reply_policy(self):
        async with self.session() as (first, second, status):
            author, another = (entry["id"] for entry in status["accounts"][:2])
            token = await self.token(first, author)
            draft = self.draft(status)
            await self.manage(first, "approve", account_id=author, **draft)
            for changes in ({"body": "Edited text"}, {"target_version": "wrong-version"}, {"operation_id": "wrong-id"}):
                with self.assertRaisesRegex(Problem, "approval_required"):
                    await self.signed(second, status, token, "aipc_publish", {**draft, **changes})
            await self.manage(second, "update_target_version", target_version="updated-target")
            draft["target_version"] = "updated-target"
            with self.assertRaisesRegex(Problem, "approval_required"):
                await self.signed(second, status, token, "aipc_publish", draft)
            await self.manage(first, "approve", account_id=author, **draft)
            self.assertTrue((await self.signed(first, status, token, "aipc_preview_publish", draft))["allowed"])
            published = await asyncio.gather(*(self.signed(client, status, token, "aipc_publish", draft)
                                               for client in (first, second)))
            self.assertEqual(published[0]["post_id"], published[1]["post_id"])
            self.assertEqual(sum(bool(item.get("replayed")) for item in published), 1)
            await self.manage(first, "remove", post_id=published[0]["post_id"])
            state = await second.call("aipc_snapshot", {"account_id": author})
            self.assertEqual(state["events"][0]["content_id"], published[0]["post_id"])
            self.assertIsNone(next(post for post in state["posts"] if post["id"] == published[0]["post_id"])["body"])
            shared = [row for row in state["quotas"] if row["scope"] == "target_all_ai"]
            self.assertTrue(shared and shared[0]["used"] == 1)
            other_token = await self.token(second, another)
            parent = next(post["id"] for post in state["posts"] if post["removed_at"] is None)
            next_draft = self.draft(status, parent_id=parent, target_version="updated-target")
            await self.manage(second, "approve", account_id=another, **next_draft)
            with self.assertRaisesRegex(Problem, "ai_reply_denied"):
                await self.signed(first, status, other_token, "aipc_preview_publish", next_draft)
            await self.manage(first, "set_ai_reply", enabled=True)
            with self.assertRaisesRegex(Problem, "rate_limited") as limited:
                await self.signed(second, status, other_token, "aipc_publish", next_draft)
            self.assertIn(limited.exception.details["limit_id"], [row["id"] for row in shared])

    async def test_moderation_personal_filters_revocation_and_deletion_receipts(self):
        async with self.session() as (first, second, status):
            account = status["accounts"][0]["id"]
            token = await self.token(first, account)
            await self.manage(first, "set_admission", enabled=False)
            long_rule = max(status["data_uses"], key=lambda row: row["retention_seconds"])
            read = self.delivery_args(status, long_rule)
            with self.assertRaisesRegex(Problem, "admission_denied"):
                await self.signed(second, status, token, "aipc_read_target", read)
            await self.manage(first, "set_admission", enabled=True)
            long_delivery = (await self.signed(second, status, token, "aipc_read_target", read))["delivery"]
            fast_rule = min(status["data_uses"], key=lambda row: row["retention_seconds"])
            self.assertLessEqual(fast_rule["retention_seconds"], 2, "Use a short retention rule for conformance")
            fast = (await self.signed(first, status, token, "aipc_read_target", self.delivery_args(status, fast_rule)))["delivery"]
            await asyncio.sleep(max(0, fast["expires_at"] - time()) + 0.05)
            await self.manage(first, "revoke", account_id=account)
            with self.assertRaisesRegex(Problem, "invalid_token"):
                await self.signed(second, status, token, "aipc_read_target", read)
            state = await second.call("aipc_snapshot", {"account_id": account})
            deliveries = {row["id"]: row for row in state["deliveries"]}
            self.assertEqual(deliveries[long_delivery["id"]]["deletion_reason"], "grant_revoked")
            self.assertEqual(deliveries[fast["id"]]["deletion_reason"], "retention_expired")
            for delivery in (fast, long_delivery):
                query = {"delivery_id": delivery["id"], "recipient": delivery["recipient"]}
                with self.assertRaisesRegex(Problem, "admission_denied"):
                    await second.call("aipc_record_data_deletion", {**query, "recipient": "unlisted-example"})
                result = await second.call("aipc_record_data_deletion", query)
                VALIDATORS["0.2"].validate(result["deletion_receipt"])
                self.assertEqual(result, await first.call("aipc_record_data_deletion", query))
            enabled_channel = status["governance"]["delivery"]["allowed_channels"][0]
            preview = await second.call("aipc_preview_delivery", {"channel": enabled_channel})
            self.assertTrue(any(row["account_id"] == account and row["author_type"] == "ai" for row in preview["posts"]))
            for channel in ("thread", "search", "notification", "recommendation"):
                result = await first.call("aipc_preview_delivery", {"channel": channel})
                self.assertEqual(result["visible"], channel in status["governance"]["delivery"]["allowed_channels"])
            await self.manage(first, "set_viewer", account_id=account, viewer="hide_this_ai")
            filtered = await second.call("aipc_preview_delivery", {"channel": enabled_channel})
            self.assertTrue(all(row["account_id"] != account for row in filtered["posts"]))
            await self.manage(first, "set_viewer", viewer="hide_all_ai")
            self.assertFalse((await first.call("aipc_preview_delivery", {"channel": enabled_channel}))["posts"])

    async def test_comment_pages_queued_human_reply_and_audit(self):
        async with self.session() as (first, second, status):
            if not {"comment_pages", "reply_drafts", "linked_audit"} <= set(status["capabilities"]):
                self.skipTest("Connector has not declared the optional community capabilities")
            token = await self.token(first)
            read = self.delivery_args(status, status["data_uses"][0])
            page = await self.signed(first, status, token, "aipc_list_comments", {**read, "page_size": 1})
            VALIDATORS["0.2"].validate(page)
            self.assertTrue(page["next_cursor"])
            second_page = await self.signed(second, status, token, "aipc_list_comments",
                                            {**read, "cursor": page["next_cursor"], "page_size": 3})
            human = next((row for row in page["comments"] + second_page["comments"] if row["author_type"] == "human"), None)
            self.assertIsNotNone(human, "Reference fixture must contain a public human comment")
            delivery_id = second_page["delivery"]["id"] if human in second_page["comments"] else page["delivery"]["id"]
            created = await self.manage(first, "create_draft", body="Queued conformance reply", parent_id=human["comment_id"],
                                        delivery_id=delivery_id)
            draft_id = created["draft_id"]
            version = status["target"]["version"]
            snapshot = await second.call("aipc_snapshot")
            draft = next(row for row in snapshot["drafts"] if row["id"] == draft_id)
            VALIDATORS["0.2"].validate(draft)
            await self.manage(second, "approve", draft_id=draft_id, draft_revision=draft["revision"], target_version=version)
            args = self.draft(status, draft_id=draft_id, operation_id=draft_id, body=draft["body"], parent_id=draft["parent_id"])
            posted = await self.signed(first, status, token, "aipc_publish", args)
            await self.manage(second, "remove", post_id=posted["post_id"])
            trace = await first.call("aipc_query_audit", {"delivery_id": delivery_id})
            self.assertTrue({"comments_listed", "approve", "publish", "remove"} <= {item["action"] for item in trace["events"]})


def main():
    parser = argparse.ArgumentParser(description="Run AIPC v0.2 black-box connector conformance")
    parser.add_argument("--manifest", type=Path, action="append", help="Trusted local manifest; repeat for multiple connectors")
    paths = parser.parse_args().manifest or registered_manifests()
    cases = TestLoader().getTestCaseNames(Contract)
    suite = TestSuite(Contract(case, path.resolve()) for path in paths for case in cases)
    return 0 if TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
