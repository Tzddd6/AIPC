"""Independent platform fixture exposing only standard MCP tool names."""

from pathlib import Path
import sys

from mcp.server import MCPServer


server = MCPServer("Example Forum")
version_path = Path(sys.argv[1])
profile = {
    "kind": "connector_status", "protocol_version": "0.2", "environment": "simulation",
    "platform": {"id": "example-forum", "name": "示例论坛"},
    "account": {"id": "forum-ai", "name": "论坛助手", "controller": "示例版主"},
    "target": {"id": "example-thread", "version": "v1"},
    "governance": {
        "rate_limits": [{"id": "forum-hour", "scope": "account", "window_seconds": 3600, "max_posts": 2, "label": "每小时"}],
        "approval": {"required": True, "bind": ["grant_id", "content_sha256", "target_id", "target_version"], "ttl_seconds": 45},
        "delivery": {"allowed_channels": ["search"], "preview_channels": ["search", "thread"]},
        "retention": {"on_revoke": "retain_published", "on_remove": "clear_body", "audit_on_remove": "retain_metadata", "audit_max_entries": 5},
    },
}


@server.tool()
def aipc_status() -> dict[str, object]:
    return profile


@server.tool()
def aipc_read_target(target_id: str, grant_status: str) -> dict[str, object]:
    if grant_status != "active":
        return {"environment": "simulation", "allowed": False, "reason": "grant_not_active"}
    if target_id != profile["target"]["id"]:
        return {"environment": "simulation", "allowed": False, "reason": "outside_demo_scope"}
    version = version_path.read_text(encoding="utf-8") if version_path.exists() else "v1"
    return {"environment": "simulation", "allowed": True, "target": {
        "id": "example-thread", "title": "示例讨论", "version": version, "published_at": "2026-12-11T02:00:00Z",
    }}


@server.tool()
def aipc_preview_publish(target_id: str, target_version: str, grant_status: str, approved: bool, usage: dict[str, int]) -> dict[str, object]:
    decision = aipc_read_target(target_id, grant_status)
    if not decision["allowed"]:
        return decision
    if decision["target"]["version"] != target_version:
        return {"environment": "simulation", "allowed": False, "reason": "target_changed"}
    if not approved:
        return {"environment": "simulation", "allowed": False, "reason": "approval_required"}
    window = profile["governance"]["rate_limits"][0]
    if usage.keys() != {window["id"]}:
        return {"environment": "simulation", "allowed": False, "reason": "invalid_usage"}
    if usage[window["id"]] >= window["max_posts"]:
        return {"environment": "simulation", "allowed": False, "reason": "rate_limited", "limit_id": window["id"]}
    return {"environment": "simulation", "allowed": True}


@server.tool()
def aipc_preview_delivery(channel: str, viewer: str, content_state: str) -> dict[str, object]:
    result = {"environment": "simulation", "visible": False}
    if content_state != "published":
        return {**result, "reason": "content_not_published"}
    if viewer != "show":
        return {**result, "reason": "viewer_filtered_ai"}
    if channel not in profile["governance"]["delivery"]["allowed_channels"]:
        return {**result, "reason": "channel_disabled"}
    return {"environment": "simulation", "visible": True}


if __name__ == "__main__":
    server.run(transport="stdio")
