"""Community controls and withdrawal of published content."""

from ..errors import Problem
from ..constraints.grant import TARGET_STATES


def set_community_rule(community, action, enabled):
    if type(enabled) is not bool:
        raise Problem("invalid_request")
    key, label = {
        "set_admission": ("enabled", "讨论串准入"),
        "set_ai_reply": ("allow_ai_to_ai_reply", "AI 回复 AI"),
        "set_selected_comments_approval": ("selected_comments_approved", "精选评论特批"),
    }[action]
    community[key] = enabled
    return f"{label} · {'开启' if enabled else '关闭'}"


def set_target_state(states, target, status):
    if status not in TARGET_STATES:
        raise Problem("invalid_request")
    previous = states.get(target["id"], target.get("target_state", "public" if target["public"] else "self_only"))
    states[target["id"]] = status
    return previous != status


def withdraw_post(posts, post_id, now):
    post = next((post for post in posts if post["id"] == post_id), None)
    if post is None or post["removed_at"] is not None:
        raise Problem("not_found")
    # Keep authorship, timestamps and operation metadata for quotas, replay and audit.
    post["body"], post["removed_at"] = None, now
    return post
