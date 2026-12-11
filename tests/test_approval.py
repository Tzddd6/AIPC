from hashlib import sha256
from unittest import TestCase

from aipc_core import Problem
from aipc_core.constraints.approval import approval_matches, check_target_version
from aipc_core.engine import approval_matches as engine_approval_matches


class ApprovalTest(TestCase):
    def test_legacy_import_and_approval_expiry(self):
        body = "caf\u00e9"
        approval = {
            "grant_id": "grant-one",
            "target_id": "thread-one",
            "target_version": "v1",
            "content_sha256": sha256(body.encode("utf-8")).hexdigest(),
            "operation_id": "publish-one",
            "parent_id": None,
            "expires_at": 100,
        }
        context = {
            "grant": {"id": "grant-one"},
            "target": {"id": "thread-one", "version": "v1"},
            "body": body,
            "operation_id": "publish-one",
            "parent_id": None,
            "now": 99,
        }

        self.assertIs(engine_approval_matches, approval_matches)
        self.assertTrue(engine_approval_matches(approval, **context))
        self.assertFalse(approval_matches(approval, **{**context, "now": 100}))
        self.assertFalse(approval_matches(approval, **{**context, "body": "cafe\u0301"}))

    def test_target_version_mismatch_retains_error_reason(self):
        with self.assertRaises(Problem) as raised:
            check_target_version("v1", "v2")
        self.assertEqual(raised.exception.code, "approval_required")
        self.assertEqual(raised.exception.details, {"reason": "target_changed"})
