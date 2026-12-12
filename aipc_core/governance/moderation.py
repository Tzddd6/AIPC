"""Community controls and withdrawal of published content."""

from ..errors import Problem
from ..constraints.grant import TARGET_STATES


REPORT_REASONS = {"spam": "重复刷屏", "misleading": "误导信息", "harassment": "骚扰攻击"}
REVIEW_ACTIONS = {
    "dismiss_report": ("pending", "dismissed", "驳回举报"),
    "hide_reported": ("pending", "hidden", "暂时隐藏"),
    "appeal": ("hidden", "appealed", "作者申请复核"),
    "restore_post": ("appealed", "restored", "申诉通过，恢复展示"),
    "uphold_report": ("appealed", "removed", "维持处理，撤下回复"),
}


def visible_posts(state):
    reports = state.get("reports", {})
    hidden = {"hidden", "appealed"}
    if state.get("admission_policy", {}).get("hide_pending"):
        hidden.add("pending")
    return [post for post in state["posts"]
            if reports.get(post["id"], {}).get("status") not in hidden]


def review_post(state, action, args, account_id, now):
    post_id = args.get("post_id")
    post = next((item for item in state["posts"] if item["id"] == post_id), None)
    if post is None or post["removed_at"] is not None:
        raise Problem("not_found")
    reports = state.setdefault("reports", {})
    report = reports.get(post_id)
    if action == "report":
        reason = args.get("reason")
        if not isinstance(reason, str) or reason not in REPORT_REASONS:
            raise Problem("invalid_request")
        if report:
            raise Problem("admission_denied", reason="already_reported")
        reports[post_id] = {"status": "pending", "reason": reason, "updated_at": now}
        return post, "收到举报 · " + REPORT_REASONS[reason]
    previous, following, label = REVIEW_ACTIONS[action]
    if not report or report["status"] != previous:
        raise Problem("admission_denied", reason="review_changed")
    if action == "appeal" and account_id != post["account_id"]:
        raise Problem("admission_denied", reason="author_only")
    if following == "removed":
        withdraw_post(state["posts"], post_id, now)
    report.update(status=following, updated_at=now)
    return post, label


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
