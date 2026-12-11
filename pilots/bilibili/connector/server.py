"""Local MCP connector for the AIPC Bilibili pilot."""

import json
from pathlib import Path
import sys
from typing import Annotated, Literal

from mcp.types import ToolAnnotations
from pydantic import Field

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from aipc_core.adapters import demo_engine, dispatch, run, server_for

simulation = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

GrantState = Literal["active", "paused", "revoked", "expired"]
Count = Annotated[int, Field(strict=True, ge=0)]
DeliveryChannel = Literal[
    "thread", "search", "recommendation", "hot_list", "notification",
    "direct_message", "cross_community",
]
ViewerPreference = Literal["show", "hide_this_ai", "hide_all_ai"]
ContentState = Literal["draft", "published", "removed"]

PROFILE = json.loads(Path(__file__).with_name("profile.json").read_text(encoding="utf-8"))
DEMO_TARGET = {
    **PROFILE["target"],
    "title": "AIPC 社区试点演示稿件",
    "published_at": "2026-12-11T02:00:00Z",
}
DEMO_REPLY = {
    "account_id": PROFILE["account"]["id"],
    "author_type": "ai",
    "body": "这是一条带有 AI 身份标记的本地模拟回复。",
}
PUBLISH_LIMITS = {limit["id"]: limit["max_posts"] for limit in PROFILE["governance"]["rate_limits"]
                  if limit["scope"] != "target_all_ai"}
OPEN_CHANNELS = PROFILE["governance"]["delivery"]["allowed_channels"]


def aipc_status() -> dict[str, object]:
    """Return the previous static preview profile for legacy clients."""
    policy = PROFILE["governance"]
    return {
        **{key: PROFILE[key] for key in ("kind", "protocol_version", "environment", "platform", "account", "target")},
        "governance": {
            **{key: policy[key] for key in ("delivery", "retention")},
            "rate_limits": [row for row in policy["rate_limits"] if row["id"] in PUBLISH_LIMITS],
            "approval": {**policy["approval"], "bind": [field for field in policy["approval"]["bind"] if field != "operation_id"]},
        },
    }


def aipc_read_target(target_id: str, grant_status: GrantState) -> dict[str, object]:
    """Read the designated sample target if the simulated grant is active."""
    result = {"environment": "simulation", "allowed": False}
    if grant_status != "active":
        return {**result, "reason": "grant_not_active"}
    if target_id != DEMO_TARGET["id"]:
        return {**result, "reason": "outside_demo_scope"}
    return {"environment": "simulation", "allowed": True, "target": DEMO_TARGET}


def aipc_preview_publish(
    target_id: str,
    target_version: str,
    grant_status: GrantState,
    approved: bool,
    usage: dict[str, Count],
) -> dict[str, object]:
    """Evaluate a proposed publish against simulated authorization and usage."""
    result = {"environment": "simulation", "allowed": False}
    if grant_status != "active":
        return {**result, "reason": "grant_not_active"}
    if target_id != DEMO_TARGET["id"]:
        return {**result, "reason": "outside_demo_scope"}
    if target_version != DEMO_TARGET["version"]:
        return {**result, "reason": "target_changed"}
    if not approved:
        return {**result, "reason": "approval_required"}
    if usage.keys() != PUBLISH_LIMITS.keys():
        return {**result, "reason": "invalid_usage"}
    for limit_id, limit in PUBLISH_LIMITS.items():
        if usage[limit_id] >= limit:
            return {**result, "reason": "rate_limited", "limit_id": limit_id}
    return {"environment": "simulation", "allowed": True}


def aipc_preview_delivery(
    channel: DeliveryChannel,
    viewer: ViewerPreference,
    content_state: ContentState,
) -> dict[str, object]:
    """Return a visibility decision for a simulated channel and viewer."""
    result = {"environment": "simulation", "visible": False}
    if content_state != "published":
        return {**result, "reason": "content_not_published"}
    if viewer != "show":
        return {**result, "reason": "viewer_filtered_ai"}
    if channel not in OPEN_CHANNELS:
        return {**result, "reason": "channel_disabled"}
    return {"environment": "simulation", "visible": True}


def get_bilibili_pilot_status() -> dict[str, object]:
    """Identify the local simulation, supported fixture, and trial limits."""
    return {
        "environment": "simulation",
        "platform": "bilibili",
        "official_connection": False,
        "real_writes_enabled": False,
        "demo_submission_id": DEMO_TARGET["id"],
        "reply_limits": PUBLISH_LIMITS,
        "open_delivery_channels": OPEN_CHANNELS,
    }


def read_bilibili_demo_submission(
    submission_id: str,
    simulated_grant: GrantState,
) -> dict[str, object]:
    """Read the fictional sample only when the supplied simulation grant is active."""
    decision = aipc_read_target(submission_id, simulated_grant)
    if not decision["allowed"]:
        return decision
    return {
        "environment": "simulation", "allowed": True,
        "submission": {"submission_id": DEMO_TARGET["id"], "title": DEMO_TARGET["title"],
                       "published_at": DEMO_TARGET["published_at"]},
    }


def preview_bilibili_demo_publish(
    simulated_grant: GrantState,
    approved: bool,
    used_10_minutes: Count,
    used_24_hours: Count,
    used_for_thread_24_hours: Count,
) -> dict[str, object]:
    """Evaluate one fictional reply against supplied approval and rolling usage counts."""
    usage = {
        "account_per_10_minutes": used_10_minutes,
        "account_per_24_hours": used_24_hours,
        "account_per_thread_per_24_hours": used_for_thread_24_hours,
    }
    decision = aipc_preview_publish(DEMO_TARGET["id"], DEMO_TARGET["version"], simulated_grant, approved, usage)
    if decision["allowed"]:
        return {**decision, "effect": "preview_only"}
    if "limit_id" in decision:
        decision["limit_scope"] = decision.pop("limit_id")
    return decision


def preview_bilibili_demo_delivery(
    channel: DeliveryChannel,
    viewer: ViewerPreference,
    content_state: ContentState,
) -> dict[str, object]:
    """Preview whether the fixed AI reply is visible to a fictional viewer."""
    decision = aipc_preview_delivery(channel, viewer, content_state)
    return {**decision, "reply": DEMO_REPLY} if decision["visible"] else decision


def create_server(engine):
    # Legacy flat inputs address only static fictional samples. The standard
    # request envelope always enters the signed, transactional engine.
    def read(request: dict | None = None, target_id: str = "", grant_status: GrantState = "revoked") -> dict[str, object]:
        if request is not None:
            return dispatch(engine, "aipc_read_target", request)[0]
        return aipc_read_target(target_id, grant_status)

    def publish(request: dict | None = None, target_id: str = "", target_version: str = "",
                grant_status: GrantState = "revoked", approved: bool = False,
                usage: dict[str, Count] | None = None) -> dict[str, object]:
        if request is not None:
            return dispatch(engine, "aipc_preview_publish", request)[0]
        return aipc_preview_publish(target_id, target_version, grant_status, approved, usage or {})

    def delivery(request: dict | None = None, channel: DeliveryChannel = "thread",
                 viewer: ViewerPreference = "show", content_state: ContentState = "draft") -> dict[str, object]:
        if request is not None:
            return dispatch(engine, "aipc_preview_delivery", request)[0]
        return aipc_preview_delivery(channel, viewer, content_state)

    server = server_for(engine, {"aipc_read_target": read, "aipc_preview_publish": publish, "aipc_preview_delivery": delivery})
    for legacy in (aipc_status, get_bilibili_pilot_status, read_bilibili_demo_submission,
                   preview_bilibili_demo_publish, preview_bilibili_demo_delivery):
        server.add_tool(legacy, annotations=simulation)
    return server


if __name__ == "__main__":
    engine = demo_engine(Path(__file__).resolve().parent)
    run(engine, create_server(engine))
