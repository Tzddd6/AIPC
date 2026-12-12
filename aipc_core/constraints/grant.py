"""Grant lifecycle and admission checks for protected actions."""

from ..errors import Problem


TARGET_STATES = ("public", "self_only", "comments_disabled", "selected_comments")
AUTONOMY_LEVELS = ("L0", "L1", "L2")
GRANT_DURATIONS = (60, 900, 3600, 86400)


def grant_duration(seconds):
    if type(seconds) is not int or seconds not in GRANT_DURATIONS:
        raise Problem("invalid_request", reason="invalid_duration")
    return seconds


def shorten_grant(grant, args, policy_version, now):
    check_active_grant(grant, policy_version, now)
    if args.get("grant_id") != grant["id"]:
        raise Problem("admission_denied", reason="grant_changed")
    expiry = now + grant_duration(args.get("duration_seconds"))
    if expiry >= grant["expires_at"]:
        raise Problem("admission_denied", reason="cannot_extend")
    grant["expires_at"] = expiry


def autonomy_level(account):
    level = account.get("autonomy_level", "L2")
    if level not in AUTONOMY_LEVELS:
        raise Problem("authorization_unavailable")
    return level


def check_autonomy(account, action):
    level = autonomy_level(account)
    if action in ("approve", "aipc_preview_publish", "aipc_publish") and level != "L2":
        raise Problem("admission_denied", reason="approval_disabled")
    if action in ("save_draft", "create_draft", "edit_draft", "cancel_draft") and level == "L0":
        raise Problem("admission_denied", reason="read_only")


def check_platform_admission(enabled):
    if not enabled:
        raise Problem("admission_denied", reason="platform_stopped", level="platform")


def new_grant(grant_id, account_id, now, policy_version, resource, data_uses, duration=86400):
    return {
        "id": grant_id, "account_id": account_id, "status": "active", "issued_at": now,
        "expires_at": now + grant_duration(duration), "policy_version": policy_version,
        "resources": [resource], "data_uses": list(data_uses),
    }


def grant_status(grant, now):
    if grant["status"] != "revoked" and now >= grant["expires_at"]:
        return "expired"
    return grant["status"]


def check_active_grant(grant, policy_version, now):
    if grant["policy_version"] != policy_version:
        raise Problem("policy_changed")
    status = grant_status(grant, now)
    if status == "paused":
        raise Problem("admission_denied", reason="account_paused", level="account")
    if status != "active":
        raise Problem("admission_denied", reason="grant_not_active")


def next_grant_status(grant, action, policy_version, now):
    current = grant_status(grant, now)
    stale = grant["policy_version"] != policy_version
    if action == "authorize" and (current in ("revoked", "expired") or stale):
        return "active"
    if action == "pause" and current == "active":
        return "paused"
    if action == "resume" and current == "paused":
        if stale:
            raise Problem("policy_changed")
        return "active"
    if action == "revoke" and current in ("active", "paused"):
        return "revoked"
    raise Problem("admission_denied", reason="invalid_grant_transition")


def check_target_scope(grant, target, community):
    if not target or target["resource"] not in grant["resources"]:
        raise Problem("admission_denied", reason="target_out_of_scope")
    status = target.get("target_state", "public" if target["public"] else "self_only")
    if status == "self_only" or not target["public"]:
        raise Problem("admission_denied", reason="target_self_only", level="target")
    if status == "comments_disabled":
        raise Problem("admission_denied", reason="target_comments_disabled", level="target")
    if status == "selected_comments" and not (community and community.get("selected_comments_approved")):
        raise Problem("admission_denied", reason="target_selected_comments", level="target")
    if status not in TARGET_STATES:
        raise Problem("authorization_unavailable", reason="target_state_unknown")
    if not community or not community["enabled"]:
        raise Problem("admission_denied", reason="community_closed", level="target")


def check_reply_target(posts, target, parent_id, community, *, visible_comments=None):
    author_type = target.get("author_type")
    if parent_id:
        if visible_comments is None:
            visible_comments = [
                {"id": post["id"], "author_type": "ai"} for post in posts
                if post["target_id"] == target["id"] and not post["removed_at"]
            ]
        parent = next((item for item in visible_comments if item["id"] == parent_id), None)
        if parent is None:
            raise Problem("admission_denied", reason="parent_unavailable")
        author_type = parent["author_type"]
    if author_type == "ai" and not community["allow_ai_to_ai_reply"]:
        raise Problem("ai_reply_denied")
