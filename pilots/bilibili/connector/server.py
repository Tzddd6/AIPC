"""Local MCP connector for the AIPC Bilibili pilot."""

from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field


server = MCPServer("AIPC Bilibili Pilot", version="0.1.0")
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

DEMO_SUBMISSION = {
    "submission_id": "demo-video-001",
    "title": "AIPC 社区试点演示稿件",
    "published_at": "2026-12-11T02:00:00Z",
}
DEMO_REPLY = {
    "account_id": "demo-ai-assistant",
    "author_type": "ai",
    "body": "这是一条带有 AI 身份标记的本地模拟回复。",
}
PUBLISH_LIMITS = {
    "account_per_10_minutes": 1,
    "account_per_24_hours": 3,
    "account_per_thread_per_24_hours": 1,
}


@server.tool(annotations=simulation)
def get_bilibili_pilot_status() -> dict[str, object]:
    """Identify the local simulation, supported fixture, and trial limits."""
    return {
        "environment": "simulation",
        "platform": "bilibili",
        "official_connection": False,
        "real_writes_enabled": False,
        "demo_submission_id": DEMO_SUBMISSION["submission_id"],
        "reply_limits": PUBLISH_LIMITS,
        "open_delivery_channels": ["thread"],
    }


@server.tool(annotations=simulation)
def read_bilibili_demo_submission(
    submission_id: str,
    simulated_grant: GrantState,
) -> dict[str, object]:
    """Read the fictional sample only when the supplied simulation grant is active."""
    result: dict[str, object] = {"environment": "simulation", "allowed": False}
    if simulated_grant != "active":
        return {**result, "reason": "grant_not_active"}
    if submission_id != DEMO_SUBMISSION["submission_id"]:
        return {**result, "reason": "outside_demo_scope"}
    return {
        "environment": "simulation",
        "allowed": True,
        "submission": DEMO_SUBMISSION,
    }


@server.tool(annotations=simulation)
def preview_bilibili_demo_publish(
    simulated_grant: GrantState,
    approved: bool,
    used_10_minutes: Count,
    used_24_hours: Count,
    used_for_thread_24_hours: Count,
) -> dict[str, object]:
    """Evaluate one fictional reply against supplied approval and rolling usage counts."""
    result: dict[str, object] = {"environment": "simulation", "allowed": False}
    if simulated_grant != "active":
        return {**result, "reason": "grant_not_active"}
    if not approved:
        return {**result, "reason": "approval_required"}

    usage = {
        "account_per_10_minutes": used_10_minutes,
        "account_per_24_hours": used_24_hours,
        "account_per_thread_per_24_hours": used_for_thread_24_hours,
    }
    for scope, limit in PUBLISH_LIMITS.items():
        if usage[scope] >= limit:
            return {**result, "reason": "rate_limited", "limit_scope": scope}

    return {"environment": "simulation", "allowed": True, "effect": "preview_only"}


@server.tool(annotations=simulation)
def preview_bilibili_demo_delivery(
    channel: DeliveryChannel,
    viewer: ViewerPreference,
    content_state: ContentState,
) -> dict[str, object]:
    """Preview whether the fixed AI reply is visible to a fictional viewer."""
    result: dict[str, object] = {"environment": "simulation", "visible": False}
    if content_state != "published":
        return {**result, "reason": "content_not_published"}
    if viewer != "show":
        return {**result, "reason": "viewer_filtered_ai"}
    if channel != "thread":
        return {**result, "reason": "channel_disabled"}
    return {"environment": "simulation", "visible": True, "reply": DEMO_REPLY}


if __name__ == "__main__":
    server.run(transport="stdio")
