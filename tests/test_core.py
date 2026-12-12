from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from aipc_core import Engine, Problem
from aipc_core.auth import LocalSigner
from aipc_core.constraints.identity import verify_identity
from aipc_core.store import SQLiteStore
from aipc_core.validation import ROOT, validate_grant, validate_profile


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def profile_and_targets():
    profile = read("pilots/bilibili/connector/profile.json")
    profile.update(policy_version="core-test-v1", accounts=[profile["account"]],
                   capabilities=["signed_requests"], data_uses=[{
                       "data_category": "public_thread_text", "recipient": "mock-model",
                       "purpose": "task_execution", "retention_seconds": 10,
                   }])
    return profile, [{**profile["target"], "title": "Test", "published_at": "2026-12-11T02:00:00Z",
                      "public": True, "resource": "demo/main", "body": "Mock content"}]


class ValidationTest(TestCase):
    def test_identity_binds_account_platform_and_provider(self):
        for name in ("bilibili", "open-forum", "discourse"):
            profile = read(f"pilots/{name}/connector/profile.json")
            platform = profile["platform"]
            for account in profile["accounts"]:
                self.assertEqual(verify_identity(platform, account), "verified_demo")
                for field in ("controller", "model_provider", "name"):
                    self.assertEqual(verify_identity(platform, {**account, field: "altered"}), "invalid")
                self.assertEqual(verify_identity({**platform, "id": "custom"}, account), "unverified")

    def test_v01_origin_digest_and_grant_subset(self):
        profile = read("examples/forum/profile.json")
        grant = read("examples/forum/grant.json")
        skill = (ROOT / "examples/forum/skills/forum-assistant/SKILL.md").read_bytes()
        validate_grant(profile, grant, skill)
        with self.assertRaises(ValueError):
            validate_profile(profile, skill + b"\n")
        remote = {**profile, "policy_url": "https://other.example/rules"}
        with self.assertRaises(ValueError):
            validate_profile(remote, skill)
        exceeded = deepcopy(grant)
        exceeded["actions"][0]["per_minute"] = 1000
        with self.assertRaises(ValueError):
            validate_grant(profile, exceeded, skill)
        exceeded = deepcopy(grant)
        exceeded["data_uses"][0]["retention_seconds"] = 1
        with self.assertRaises(ValueError):
            validate_grant(profile, exceeded, skill)


class CoreTest(TestCase):
    def setUp(self):
        work = self.enterContext(TemporaryDirectory())
        self.now = 1600000000
        self.store = SQLiteStore(Path(work) / "state.db")
        self.profile, self.targets = profile_and_targets()
        self.engine = Engine(self.profile, self.targets, self.store, clock=lambda: self.now)
        self.grant = self.engine.execute("aipc_snapshot")["grant"]
        self.signer = LocalSigner()
        self.token = self.engine.execute("aipc_issue_token", {"grant_id": self.grant["id"],
                                                        "public_key": self.signer.public_key})["token"]

    def call(self, action, payload, signer=None, engine=None):
        authorization = (signer or self.signer).sign("bilibili", action, self.token, payload, now=self.now)
        return (engine or self.engine).execute(action, payload, authorization)

    def test_policy_bounds_noop_and_approval_expiry(self):
        def manage(action, **args):
            return self.engine.execute("aipc_manage", {"action": action, **args})

        initial = self.engine.execute("aipc_snapshot")
        policy = initial["admission_policy"]
        version = initial["policy_version"]
        for change in ({"channels": ["search"]}, {"channels": ["thread", "thread"]}, {"max_level": "L3"},
                       {"approval_seconds": 601}, {"approval_seconds": True}, {"hide_pending": "yes"},
                       {"max_grant_seconds": 70}, {"skip_approval": True}):
            with self.assertRaisesRegex(Problem, "invalid_request"):
                manage("set_platform_policy", previous_version=version, policy={**policy, **change})
        self.assertFalse(manage("set_platform_policy", previous_version=version, policy=policy)["changed"])
        self.assertTrue(self.call("aipc_introspect", {})["active"])
        post = dict(body="Review", target_version=self.profile["target"]["version"], operation_id="review")
        manage("approve", **post)
        manage("set_platform_policy", previous_version=version, policy={**policy, "approval_seconds": 15})
        self.assertIsNone(self.engine.execute("aipc_snapshot")["approval"])
        with self.assertRaisesRegex(Problem, "policy_changed"):
            manage("authorize", previous_version=version)
        manage("authorize")
        manage("approve", **post)
        queued = manage("create_draft", body="Queue")
        draft = self.engine.execute("aipc_snapshot")["drafts"][0]
        manage("approve", **queued, draft_revision=draft["revision"], target_version=post["target_version"])
        approved = self.engine.execute("aipc_snapshot")
        for approval in (approved["approval"], approved["drafts"][0]["approval"]):
            self.assertEqual(approval["expires_at"], self.now + 15)
        self.now += 15
        expired = self.engine.execute("aipc_snapshot")
        self.assertIsNone(expired["approval"])
        self.assertIsNone(expired["drafts"][0]["approval"])

    def test_autonomy_changes_invalidate_tokens_and_both_approvals(self):
        def manage(action, **args):
            return self.engine.execute("aipc_manage", {"action": action, **args})

        def change(previous, level):
            manage("set_autonomy", previous_level=previous, level=level, grant_id=self.grant["id"])

        self.assertEqual(self.engine.execute("aipc_snapshot")["autonomy_level"], "L2")
        version = self.profile["target"]["version"]
        post = dict(body="Review me", target_id=self.profile["target"]["id"],
                    target_version=version, operation_id="primary")
        manage("approve", **post)
        draft_id = manage("create_draft", body="Queued")["draft_id"]
        draft = self.engine.execute("aipc_snapshot")["drafts"][0]
        manage("approve", draft_id=draft_id, draft_revision=draft["revision"], target_version=version)
        change("L2", "L1")
        with self.assertRaisesRegex(Problem, "invalid_token"):
            self.call("aipc_publish", post)
        self.token = self.engine.execute("aipc_issue_token", {
            "grant_id": self.grant["id"], "public_key": self.signer.public_key,
        })["token"]
        for action in ("aipc_preview_publish", "aipc_publish"):
            with self.assertRaisesRegex(Problem, "admission_denied"):
                self.call(action, {**post, "level": "L2"})
        with self.assertRaisesRegex(Problem, "admission_denied"):
            manage("approve", draft_id=draft_id, draft_revision=draft["revision"], target_version=version)
        manage("save_draft", body="Still editable")
        change("L1", "L0")
        for action in ("save_draft", "create_draft", "edit_draft", "cancel_draft", "approve"):
            with self.assertRaisesRegex(Problem, "admission_denied"):
                manage(action, draft_id=draft_id, body="Forbidden")
        with self.assertRaisesRegex(Problem, "invalid_request"):
            change("L0", "L3")
        with self.assertRaisesRegex(Problem, "admission_denied"):
            change("L2", "L1")
        change("L0", "L2")
        restored = self.engine.execute("aipc_snapshot")
        self.assertIsNone(restored["approval"])
        self.assertIsNone(restored["drafts"][0]["approval"])
        self.assertEqual(restored["draft"], "Still editable")
        self.assertEqual(restored["events"][0]["action"], "set_autonomy")

    def test_proof_binding_replay_expiry_and_policy(self):
        action = "aipc_introspect"
        authorization = self.signer.sign("bilibili", action, self.token, {}, now=self.now)
        self.assertTrue(self.engine.execute(action, {}, authorization)["active"])
        with self.assertRaisesRegex(Problem, "invalid_token"):
            self.engine.execute(action, {}, authorization)
        with self.assertRaisesRegex(Problem, "invalid_token"):
            self.call(action, {}, signer=LocalSigner())
        changed = Engine(self.profile, self.targets, self.store, clock=lambda: self.now)
        changed.execute("aipc_manage", {"action": "rotate_policy", "policy_version": "core-v2"})
        with self.assertRaisesRegex(Problem, "policy_changed"):
            self.call(action, {})
        self.now += 300
        with self.assertRaisesRegex(Problem, "invalid_token"):
            self.call(action, {})

    def test_concurrent_idempotency_and_rate_limit_after_removal(self):
        target = self.targets[0]
        data = {"target_id": target["id"], "target_version": target["version"], "body": "Text", "operation_id": "test-op"}
        self.engine.execute("aipc_manage", {"action": "approve", **data})
        another = Engine(self.profile, self.targets, self.store, clock=lambda: self.now)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.call, "aipc_publish", data, None, engine) for engine in (self.engine, another)]
            results = [future.result() for future in futures]
        self.assertEqual(results[0]["post_id"], results[1]["post_id"])
        self.assertEqual(sum(bool(result.get("replayed")) for result in results), 1)
        self.engine.execute("aipc_manage", {"action": "remove", "post_id": results[0]["post_id"]})
        data["operation_id"] = "new-op"
        self.engine.execute("aipc_manage", {"action": "approve", **data})
        with self.assertRaises(Problem) as error:
            self.call("aipc_publish", data, engine=another)
        self.assertEqual(error.exception.status, 429)
        self.assertEqual(error.exception.headers["Retry-After"], "86400")

    def test_temporary_grant_bounds_tokens_approvals_and_cleanup(self):
        def manage(action, **args):
            return self.engine.execute("aipc_manage", {"action": action, **args})

        grant_id = self.grant["id"]
        for duration in (0, True, 60.0, 86401):
            with self.assertRaisesRegex(Problem, "invalid_request"):
                manage("shorten_grant", grant_id=grant_id, duration_seconds=duration)
        manage("shorten_grant", grant_id=grant_id, duration_seconds=60)
        with self.assertRaisesRegex(Problem, "invalid_token"):
            self.call("aipc_introspect", {})
        with self.assertRaisesRegex(Problem, "admission_denied"):
            manage("shorten_grant", grant_id=grant_id, duration_seconds=900)
        issued = self.engine.execute("aipc_issue_token", {"grant_id": grant_id, "public_key": self.signer.public_key})
        self.token = issued["token"]
        self.assertEqual(issued["expires_at"], self.now + 60)
        manage("approve", body="temporary", operation_id="test")
        self.assertEqual(self.engine.execute("aipc_snapshot")["approval"]["expires_at"], self.now + 60)
        self.now += 58
        self.call("aipc_read_target", {"target_id": self.targets[0]["id"], "recipient": "mock-model",
                                      "purpose": "task_execution", "data_category": "public_thread_text"})
        manage("pause")
        self.now += 2
        expired = self.engine.execute("aipc_snapshot")
        self.assertEqual(expired["grant"]["status"], "expired")
        self.assertEqual(expired["deliveries"][0]["deletion_reason"], "grant_expired")
        self.assertIsNone(expired["approval"])
        with self.assertRaisesRegex(Problem, "admission_denied"):
            manage("resume")
        manage("authorize", duration_seconds=900)
        renewed = self.engine.execute("aipc_snapshot")
        self.assertEqual(renewed["grant"]["expires_at"], self.now + 900)
        self.assertEqual(sum(e["action"] == "grant_expired" for e in renewed["events"]), 1)
        with self.assertRaisesRegex(Problem, "admission_denied"):
            manage("shorten_grant", grant_id=grant_id, duration_seconds=60)

    def test_data_lifecycle_and_no_body_in_audit(self):
        data = {"target_id": self.targets[0]["id"], "recipient": "mock-model", "purpose": "task_execution",
                "data_category": "public_thread_text"}
        with self.assertRaisesRegex(Problem, "admission_denied"):
            self.call("aipc_read_target", {**data, "purpose": "training"})
        delivery = self.call("aipc_read_target", data)["delivery"]
        self.now += 10
        state = self.engine.execute("aipc_snapshot")
        self.assertEqual(state["deliveries"][0]["deletion_reason"], "retention_expired")
        receipt = self.engine.execute("aipc_record_data_deletion", {"delivery_id": delivery["id"], "recipient": "mock-model"})
        self.assertEqual(receipt["deletion_receipt"]["deleted_at"], self.now)
        self.assertNotIn("Mock content", json.dumps(state["events"]))

    def test_policy_reauthorization_requests_deletion_for_old_grant(self):
        data = {"target_id": self.targets[0]["id"], "recipient": "mock-model", "purpose": "task_execution",
                "data_category": "public_thread_text"}
        delivery = self.call("aipc_read_target", data)["delivery"]
        self.engine.execute("aipc_manage", {"action": "rotate_policy", "policy_version": "core-v2"})
        self.engine.execute("aipc_manage", {"action": "authorize"})
        state = self.engine.execute("aipc_snapshot")
        self.assertNotEqual(state["grant"]["id"], delivery["grant_id"])
        self.assertEqual(state["deliveries"][0]["deletion_reason"], "grant_revoked")
        self.assertEqual([event["action"] for event in state["events"][:2]], ["authorize", "deletion_requested"])

    def test_grant_expiry_and_unavailable_authority_fail_closed(self):
        data = {"target_id": self.targets[0]["id"], "recipient": "mock-model", "purpose": "task_execution",
                "data_category": "public_thread_text"}
        self.call("aipc_read_target", data)
        self.now += 86400
        state = self.engine.execute("aipc_snapshot")
        self.assertEqual(state["grant"]["status"], "expired")
        self.assertEqual(state["deliveries"][0]["deletion_reason"], "grant_expired")

        class UnavailableStore:
            def transaction(self, *args):
                raise sqlite3.OperationalError("offline")

        engine = Engine(self.profile, self.targets, UnavailableStore())
        with self.assertRaisesRegex(Problem, "authorization_unavailable"):
            engine.execute("aipc_snapshot")
