"""Distribution channels, viewer preferences and visible AI content."""

from ..errors import Problem
from ..validation import CHANNELS


VIEWERS = ("show", "hide_this_ai", "hide_all_ai")


def viewer_preference(preference, account_id):
    if preference not in VIEWERS:
        raise Problem("invalid_request")
    return {"preference": preference, "blocked_account": account_id if preference == "hide_this_ai" else None}


def work_visibility(target, viewer):
    if target is None or not target["public"] or target.get("target_state") == "self_only":
        return "target_self_only"
    if target.get("contains_ai_generated_content", False) and viewer.get("hide_ai_generated_works", False):
        return "viewer_filtered_ai_work"
    if target.get("author_type") == "ai" and (
        viewer["preference"] == "hide_all_ai" or
        (viewer["preference"] == "hide_this_ai" and target.get("account_id") == viewer["blocked_account"])
    ):
        return "viewer_filtered_ai"
    return None


def preview_delivery(posts, accounts, viewer, allowed_channels, target_id, channel, *, target=None):
    if channel not in CHANNELS:
        raise Problem("invalid_request")
    work = None
    if target is not None:
        blocked = work_visibility(target, viewer)
        if blocked:
            return {"visible": False, "reason": blocked, "posts": [], "work": None}
        work = {"id": target["id"], "title": target["title"], "author_type": target.get("author_type", "human"),
                "contains_ai_generated_content": target.get("contains_ai_generated_content", False)}
        if channel in allowed_channels and target.get("target_state") in ("comments_disabled", "selected_comments"):
            return {"visible": False, "reason": f"target_{target['target_state']}", "posts": [], "work": work}
    published = [post for post in posts if post["target_id"] == target_id and post["removed_at"] is None]
    if not published:
        return {"visible": False, "reason": "content_not_published", "posts": [],
                "work": work if channel in allowed_channels else None}
    if channel not in allowed_channels:
        return {"visible": False, "reason": "channel_disabled", "posts": [], "work": None}
    if viewer["preference"] == "hide_all_ai":
        published = []
    elif viewer["preference"] == "hide_this_ai":
        published = [post for post in published if post["account_id"] != viewer["blocked_account"]]
    visible_posts = [
        {"id": post["id"], "body": post["body"], "created_at": post["created_at"], "author_type": "ai",
         "account_id": post["account_id"], "author_name": accounts[post["account_id"]]["name"]}
        for post in published
    ]
    return {"visible": bool(visible_posts), "reason": None if visible_posts else "viewer_filtered_ai",
            "posts": visible_posts, "work": work}
