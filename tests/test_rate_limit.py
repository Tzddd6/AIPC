from unittest import TestCase

from aipc_core import Problem
from aipc_core.constraints.rate_limit import check_publication_quota, rolling_windows
from aipc_core.engine import rolling_windows as engine_rolling_windows


class PublicationQuotaTest(TestCase):
    def test_window_boundary_removal_and_scope(self):
        posts = [
            {"account_id": "a", "target_id": "topic", "created_at": 940},
            {"account_id": "a", "target_id": "topic", "created_at": 950, "removed_at": 990},
            {"account_id": "a", "target_id": "other", "created_at": 960},
            {"account_id": "b", "target_id": "topic", "created_at": 980},
            {"account_id": "b", "target_id": "other", "created_at": 985},
            {"account_id": "a", "target_id": "topic", "created_at": 1000},
            {"account_id": "a", "target_id": "topic", "created_at": 1001},
        ]
        windows = [
            {"id": "account", "scope": "account", "window_seconds": 60, "max_posts": 2},
            {"id": "account-topic", "scope": "account_target", "window_seconds": 60, "max_posts": 3},
            {"id": "topic-total", "scope": "target_all_ai", "window_seconds": 60, "max_posts": 3},
        ]

        self.assertIs(engine_rolling_windows, rolling_windows)
        rows = rolling_windows(posts, windows, "a", "topic", now=1000)
        self.assertEqual(
            [(row["id"], row["used"], row["retry_at"]) for row in rows],
            [("account", 3, 1020), ("account-topic", 2, None), ("topic-total", 3, 1010)],
        )

    def test_intersecting_limits_wait_for_the_last_window(self):
        posts = [{"account_id": "a", "target_id": "topic", "created_at": 990}]
        windows = [
            {"id": "account", "scope": "account", "window_seconds": 60, "max_posts": 1},
            {"id": "topic-total", "scope": "target_all_ai", "window_seconds": 120, "max_posts": 1},
        ]

        with self.assertRaises(Problem) as raised:
            check_publication_quota(posts, windows, "a", "topic", now=1000)

        error = raised.exception
        self.assertEqual(error.code, "rate_limited")
        self.assertEqual(error.details, {
            "limit_id": "topic-total", "retry_at": 1110, "blocked_windows": ["account", "topic-total"],
        })
        self.assertEqual(error.headers["Retry-After"], "110")
        self.assertIsNone(check_publication_quota(posts, windows, "a", "topic", now=1110))
