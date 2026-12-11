"""Public comment projections and stable ID-based pagination."""

from ..errors import Problem


CONTENT_TRUST = "untrusted_community_text"


def public_comments(target, posts):
    fixtures = [item for item in target.get("comments", ()) if item.get("public", True)]
    selected_only = target.get("target_state") == "selected_comments"
    if selected_only:
        fixtures = [item for item in fixtures if item.get("selected") is True]
    published = [
        {"id": post["id"], "parent_id": post.get("parent_id"), "author_type": "ai",
         "summary": "AI 账号发布的模拟回复。", "created_at": post["created_at"]}
        for post in posts if post["target_id"] == target["id"] and post["removed_at"] is None
        and (not selected_only or post.get("selected") is True)
    ]
    comments = fixtures + published
    by_id = {item["id"]: item for item in comments}
    visible = []
    for item in comments:
        parent_id = item.get("parent_id")
        ancestors = {item["id"]}
        while parent_id in by_id and parent_id not in ancestors:
            ancestors.add(parent_id)
            parent_id = by_id[parent_id].get("parent_id")
        if parent_id is None:
            visible.append(item)
    return visible


def comment_page(comments, cursor, page_size):
    ordered = sorted(comments, key=lambda item: (item["created_at"], item["id"]), reverse=True)
    if cursor is not None:
        anchor = next((index for index, item in enumerate(ordered) if item["id"] == cursor), None)
        if anchor is None:
            raise Problem("invalid_request", reason="invalid_comment_cursor")
        ordered = ordered[anchor + 1:]
    page = ordered[:page_size]
    return {
        "kind": "comment_page", "content_trust": CONTENT_TRUST,
        "comments": [
            {"comment_id": item["id"], "parent_id": item.get("parent_id"), "author_type": item["author_type"],
             "summary": item["summary"], "created_at": item["created_at"]}
            for item in page
        ],
        "next_cursor": page[-1]["id"] if len(ordered) > page_size else None,
    }
