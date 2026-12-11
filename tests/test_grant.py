from unittest import TestCase

from aipc_core import Problem
from aipc_core.auth import LocalAuthority, LocalSigner, message, token_digest
from aipc_core.constraints import auth
from aipc_core.constraints.grant import check_active_grant, grant_status, next_grant_status
from aipc_core.engine import grant_status as engine_grant_status


class GrantTest(TestCase):
    def test_legacy_imports(self):
        self.assertIs(grant_status, engine_grant_status)
        for symbol in (LocalAuthority, LocalSigner, message, token_digest):
            self.assertIs(symbol, getattr(auth, symbol.__name__))

    def test_paused_grant_requires_current_policy_to_resume(self):
        grant = {"status": "paused", "expires_at": 100, "policy_version": "v1"}
        self.assertEqual(next_grant_status(grant, "resume", "v1", 99), "active")
        with self.assertRaisesRegex(Problem, "policy_changed"):
            next_grant_status(grant, "resume", "v2", 99)
        self.assertEqual(next_grant_status(grant, "authorize", "v2", 99), "active")
        with self.assertRaises(Problem) as error:
            next_grant_status(grant, "resume", "v2", 100)
        self.assertEqual(error.exception.details["reason"], "invalid_grant_transition")

    def test_active_access_checks_policy_before_status(self):
        grant = {"status": "active", "expires_at": 100, "policy_version": "v1"}
        check_active_grant(grant, "v1", 99)
        with self.assertRaisesRegex(Problem, "policy_changed"):
            check_active_grant(grant, "v2", 100)
        with self.assertRaises(Problem) as error:
            check_active_grant(grant, "v1", 100)
        self.assertEqual(error.exception.details["reason"], "grant_not_active")
