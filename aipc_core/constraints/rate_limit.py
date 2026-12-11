"""Rolling limits shared by connectors on the same platform."""

from ..errors import Problem


COMMENT_LIMITS = {"window_seconds": 60, "max_page_size": 5, "max_pages": 5, "max_items": 10}


def check_comment_page_size(size, limits, now):
    if size > limits["max_page_size"]:
        raise Problem("rate_limited", now=now, limit_id="comment-page-size", retry_at=now + limits["window_seconds"],
                      max_page_size=limits["max_page_size"])


def blocked_comment_windows(reads, account_id, count, limits, now):
    window = limits["window_seconds"]
    recent = sorted((read for read in reads if read["account_id"] == account_id and now - window < read["at"] <= now),
                    key=lambda read: read["at"])
    for limit_id, weight, requested, maximum in (
        ("comment-pages", "pages", 1, limits["max_pages"]),
        ("comment-items", "items", count, limits["max_items"]),
    ):
        excess = sum(row[weight] for row in recent) + requested - maximum
        if excess <= 0:
            continue
        cleared = 0
        for row in recent:
            cleared += row[weight]
            if cleared >= excess:
                retry_at = row["at"] + window
                break
        else:
            retry_at = now + window
        yield limit_id, retry_at


def enforce_comment_quota(reads, account_id, count, limits, now):
    blocked = list(blocked_comment_windows(reads, account_id, count, limits, now))
    if blocked:
        limit_id, retry_at = max(blocked, key=lambda limit: limit[1])
        raise Problem("rate_limited", now=now, limit_id=limit_id, retry_at=retry_at,
                      blocked_windows=[key for key, _ in blocked])


def check_read_quota(reads, grant_id, maximum, now):
    """Check the grant's already-pruned one-minute read window."""
    recent = [read["at"] for read in reads if read["grant_id"] == grant_id]
    if len(recent) >= maximum:
        raise Problem("rate_limited", now=now, limit_id="grant-read-minute", retry_at=recent[-maximum] + 60)


def rolling_windows(posts, windows, account_id, target_id, now):
    """Count publications in each window, including ones later removed."""
    rows = []
    for window in windows:
        scope = window["scope"]
        seconds = window["window_seconds"]
        stamps = sorted(
            post["created_at"] for post in posts
            if now - seconds < post["created_at"] <= now
            and (scope == "target_all_ai" or post["account_id"] == account_id)
            and (scope == "account" or post["target_id"] == target_id)
        )
        maximum = window["max_posts"]
        retry_at = stamps[-maximum] + seconds if len(stamps) >= maximum else None
        rows.append({**window, "used": len(stamps), "retry_at": retry_at})
    return rows


def check_publication_quota(posts, windows, account_id, target_id, now):
    """Raise a rate-limit problem until all saturated windows allow publication."""
    limits = rolling_windows(posts, windows, account_id, target_id, now)
    blocked = [row for row in limits if row["retry_at"] is not None]
    if blocked:
        last_to_clear = max(blocked, key=lambda row: row["retry_at"])
        raise Problem(
            "rate_limited", now=now,
            limit_id=last_to_clear["id"], retry_at=last_to_clear["retry_at"],
            blocked_windows=[row["id"] for row in blocked],
        )
