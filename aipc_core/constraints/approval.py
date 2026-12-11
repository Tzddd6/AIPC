"""Publication checks for the approved body and target version."""

from ..errors import Problem
from ..validation import VALIDATORS, digest


def check_target_version(requested_version, current_version):
    if requested_version != current_version:
        raise Problem("approval_required", reason="target_changed")


def create_approval(*, grant, target, body, operation_id, parent_id, now, ttl):
    approval = {
        "kind": "approval_record", "grant_id": grant["id"], "target_id": target["id"],
        "target_version": target["version"], "content_sha256": digest(body.encode()), "operation_id": operation_id,
        "parent_id": parent_id, "expires_at": min(now + ttl, grant["expires_at"]),
    }
    VALIDATORS["0.2"].validate(approval)
    return approval


def approval_matches(approval, *, grant, target, body, operation_id, parent_id, now):
    """Check a live approval against the exact publication being attempted."""
    return bool(approval and now < approval["expires_at"] and (
        approval["grant_id"], approval["target_id"], approval["target_version"],
        approval["content_sha256"], approval["operation_id"], approval["parent_id"],
    ) == (grant["id"], target["id"], target["version"], digest(body.encode()), operation_id, parent_id))
