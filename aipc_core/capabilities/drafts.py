"""Account-scoped reply drafts and their human approval records."""

from ..errors import Problem


def primary_draft_parent(account):
    approval = account["approval"]
    return account.get("draft_parent_id", approval["parent_id"] if approval else None)


def get_draft(account, draft_id):
    if not isinstance(draft_id, str):
        raise Problem("invalid_request")
    draft = account.get("drafts", {}).get(draft_id)
    if draft is None:
        raise Problem("not_found", reason="draft_not_found")
    return draft


def save_draft(account, draft_id, *, target_id, body, parent_id, delivery_id, now):
    queue = account.setdefault("drafts", {})
    content = {"target_id": target_id, "body": body, "parent_id": parent_id, "delivery_id": delivery_id}
    draft = queue.get(draft_id)
    if draft is None:
        draft = {"kind": "reply_draft", "id": draft_id, **content, "updated_at": now, "revision": 1, "approval": None}
        queue[draft_id] = draft
    elif any(draft[key] != value for key, value in content.items()):
        draft.update(content, updated_at=now, revision=draft["revision"] + 1, approval=None)
    return draft
