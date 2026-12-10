"""Loopback-only account console for the fictional Bilibili pilot."""

import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from time import time
from uuid import uuid4

from mcp import Client, StdioServerParameters
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles


HERE = Path(__file__).resolve().parent
DEFAULT_STATE = HERE.parents[2] / ".aipc-local" / "account-console.json"
ACCOUNT = {"id": "demo-ai-assistant", "name": "互助投稿助手", "controller": "小林 · 模拟 UP 主"}
TARGET_VERSION = "demo-thread-v1"
CHANNELS = ("thread", "search", "recommendation", "hot_list", "notification", "direct_message", "cross_community")
PREFERENCES = ("show", "hide_this_ai", "hide_all_ai")
WINDOWS = (
    ("account_per_10_minutes", "10 分钟内", 600),
    ("account_per_24_hours", "24 小时内", 86400),
    ("account_per_thread_per_24_hours", "同一讨论串 · 24 小时", 86400),
)
log = logging.getLogger(__name__)


def new_grant(now):
    return {"id": f"grant-{uuid4().hex[:8]}", "status": "active", "issued_at": now, "expires_at": now + 86400}


def initial_state(target, now):
    return {
        "grant": new_grant(now),
        "draft": "感谢分享！如果想试用社区助手，可以先查看这条讨论里的 AIPC 准入说明。",
        "approval": None,
        "posts": [{
            "id": "demo-reply-001",
            "target": target,
            "body": "欢迎来到试点讨论。你可以在右侧切换查看偏好，观察这条 AI 回复如何显示。",
            "created_at": now - 90000,
            "removed_at": None,
        }],
        "viewer": "show",
        "events": [{"kind": "authorize", "at": now, "label": "为模拟账号签发授权"}],
    }


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as pending:
        staged = Path(pending.name)
        try:
            json.dump(state, pending, ensure_ascii=False, indent=2)
            pending.flush()
            pending.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def active_status(grant, now):
    if grant["status"] == "active" and now >= grant["expires_at"]:
        return "expired"
    return grant["status"]


def counts(posts, target, limits, now):
    rows = []
    for key, label, seconds in WINDOWS:
        stamps = sorted(
            post["created_at"] for post in posts
            if now - seconds < post["created_at"] <= now
            and (key != "account_per_thread_per_24_hours" or post["target"] == target)
        )
        limit = limits[key]
        rows.append({
            "key": key,
            "label": label,
            "limit": limit,
            "used": len(stamps),
            "retry_at": stamps[-limit] + seconds if len(stamps) >= limit else None,
        })
    return rows


def approval_matches(approval, body, grant, target, now):
    return bool(
        approval
        and approval["grant_id"] == grant["id"]
        and approval["target"] == target
        and approval["target_version"] == TARGET_VERSION
        and approval["content_sha256"] == sha256(body.encode("utf-8")).hexdigest()
        and now < approval["expires_at"]
    )


class Rejected(Exception):
    def __init__(self, code, status=409, **details):
        self.code = code
        self.status = status
        self.details = details


class Console:
    def __init__(self, client, status, path):
        self.client = client
        self.path = path
        self.limits = status["reply_limits"]
        self.channels = status["open_delivery_channels"]
        self.target = status["demo_submission_id"]
        self.lock = asyncio.Lock()
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else initial_state(self.target, time())
        if not path.exists():
            save_state(path, self.data)

    async def tool(self, name, **arguments):
        try:
            async with asyncio.timeout(5):
                result = await self.client.call_tool(name, arguments)
            response = result.structured_content
            if not result.is_error and response and response.get("environment") == "simulation":
                return response
        except Exception:
            log.exception("Local MCP request failed: %s", name)
        raise Rejected("connector_unavailable", 503)

    def commit(self, data, kind, label, now):
        data["events"] = ([{"kind": kind, "at": now, "label": label}] + data["events"])[:30]
        save_state(self.path, data)
        self.data = data

    async def snapshot(self):
        async with self.lock:
            now = time()
            data = deepcopy(self.data)
            grant = data["grant"]
            grant["status"] = active_status(grant, now)
            connected = True
            try:
                read = await self.tool(
                    "read_bilibili_demo_submission", submission_id=self.target, simulated_grant=grant["status"]
                )
            except Rejected:
                connected = False
                read = {}

            approval = data["approval"]
            data["approval"] = (
                {"expires_at": approval["expires_at"]}
                if grant["status"] == "active" and approval_matches(approval, data["draft"], grant, self.target, now)
                else None
            )
            return {
                **data,
                "account": ACCOUNT,
                "connector_connected": connected,
                "submission": read.get("submission"),
                "quotas": counts(data["posts"], self.target, self.limits, now),
                "open_channels": self.channels,
            }

    async def change(self, command):
        async with self.lock:
            data = deepcopy(self.data)
            grant = data["grant"]
            action = command.get("action")
            now = time()
            status = active_status(grant, now)
            if action == "authorize":
                if status == "active":
                    raise Rejected("already_active")
                data["grant"] = new_grant(now)
                data["approval"] = None
                label = "为模拟账号签发新授权"
            elif action == "revoke":
                if status != "active":
                    raise Rejected("grant_not_active")
                grant["status"] = "revoked"
                grant["revoked_at"] = now
                data["approval"] = None
                label = "撤销授权并作废未使用审批"
            elif action in ("save_draft", "approve", "publish"):
                body = command.get("body")
                if not isinstance(body, str) or not body.strip() or len(body) > 500:
                    raise Rejected("invalid_draft", 400)
                if action == "save_draft":
                    if body != data["draft"]:
                        data["approval"] = None
                    data["draft"] = body
                    label = "保存回复草稿"
                elif action == "approve":
                    if status != "active":
                        raise Rejected("grant_not_active")
                    data["draft"] = body
                    data["approval"] = {
                        "grant_id": grant["id"],
                        "target": self.target,
                        "target_version": TARGET_VERSION,
                        "content_sha256": sha256(body.encode("utf-8")).hexdigest(),
                        "expires_at": now + 600,
                    }
                    label = "批准当前正文和目标讨论串"
                else:
                    operation = command.get("operation_id")
                    if not isinstance(operation, str) or len(operation) != 36:
                        raise Rejected("invalid_operation", 400)
                    body_hash = sha256(body.encode("utf-8")).hexdigest()
                    if status == "active":
                        existing = next((post for post in data["posts"] if post.get("operation_id") == operation), None)
                        if existing:
                            if existing["grant_id"] != grant["id"] or existing["content_sha256"] != body_hash:
                                raise Rejected("operation_conflict")
                            return {"post_id": existing["id"], "replayed": True}
                    usage = counts(data["posts"], self.target, self.limits, now)
                    outcome = await self.tool(
                        "preview_bilibili_demo_publish",
                        simulated_grant=status,
                        approved=approval_matches(data["approval"], body, grant, self.target, now),
                        used_10_minutes=usage[0]["used"],
                        used_24_hours=usage[1]["used"],
                        used_for_thread_24_hours=usage[2]["used"],
                    )
                    if not outcome["allowed"]:
                        reason = outcome["reason"]
                        label = {"rate_limited": "达到发帖额度", "approval_required": "审批缺失或正文已修改",
                                 "grant_not_active": "授权无效"}[reason]
                        self.commit(data, "denied", f"发布被拒绝 · {label}", now)
                        raise Rejected(reason, 429 if reason == "rate_limited" else 403,
                                       limit_scope=outcome.get("limit_scope"))
                    post = {
                        "id": f"reply-{uuid4().hex[:10]}", "body": body, "created_at": now, "removed_at": None,
                        "target": self.target, "operation_id": operation, "grant_id": grant["id"], "content_sha256": body_hash,
                    }
                    data["posts"].insert(0, post)
                    data["draft"] = ""
                    data["approval"] = None
                    self.commit(data, action, "模拟发布 AI 回复", now)
                    return {"post_id": post["id"]}
            elif action == "remove":
                post = next((post for post in data["posts"] if post["id"] == command.get("post_id")), None)
                if post is None or post["removed_at"]:
                    raise Rejected("post_unavailable", 404)
                post["removed_at"] = now
                post["body"] = None
                label = "撤下 AI 回复并清除可见正文"
            elif action == "set_viewer":
                viewer = command.get("viewer")
                if viewer not in PREFERENCES:
                    raise Rejected("invalid_viewer", 400)
                if viewer == data["viewer"]:
                    return {}
                data["viewer"] = viewer
                preference = {"show": "显示 AI 内容", "hide_this_ai": "屏蔽此 AI 账号", "hide_all_ai": "隐藏全部 AI 账号"}
                label = f"更新观众偏好 · {preference[viewer]}"
            else:
                raise Rejected("invalid_action", 400)
            self.commit(data, action, label, now)
            return {}

    async def preview(self, channel):
        if channel not in CHANNELS:
            raise Rejected("invalid_channel", 400)
        async with self.lock:
            posts = self.data["posts"]
            content_state = "published" if any(post["removed_at"] is None for post in posts) else "removed"
            result = await self.tool(
                "preview_bilibili_demo_delivery",
                channel=channel,
                viewer=self.data["viewer"],
                content_state=content_state,
            )
            return {
                "visible": result["visible"],
                "reason": result.get("reason"),
                "posts": [
                    {"id": post["id"], "body": post["body"], "created_at": post["created_at"], "author_type": "ai"}
                    for post in posts if post["removed_at"] is None
                ] if result["visible"] else [],
            }


def response(data, status=200):
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


async def handle(request: Request):
    console = request.app.state.console
    try:
        if request.url.path == "/api/state":
            return response(await console.snapshot())
        if request.url.path == "/api/preview":
            return response(await console.preview(request.query_params.get("channel", "thread")))
        origin = request.headers.get("origin")
        if origin is not None and origin != str(request.base_url).rstrip("/"):
            raise Rejected("invalid_origin", 403)
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            raise Rejected("invalid_request", 415)
        try:
            body = await request.json()
        except (ValueError, UnicodeError):
            raise Rejected("invalid_request", 400) from None
        if not isinstance(body, dict):
            raise Rejected("invalid_request", 400)
        return response(await console.change(body))
    except Rejected as error:
        return response({"error": error.code, **error.details}, error.status)


@asynccontextmanager
async def lifespan(app):
    params = StdioServerParameters(command=sys.executable, args=["-B", str(HERE.parent / "connector" / "server.py")])
    async with Client(params) as client:
        result = await client.call_tool("get_bilibili_pilot_status", {})
        status = result.structured_content
        if result.is_error or not status or status.get("environment") != "simulation" or status.get("official_connection"):
            raise RuntimeError("The Bilibili console requires the local simulation connector.")
        path = Path(os.environ.get("AIPC_DEMO_STATE", str(DEFAULT_STATE)))
        app.state.console = Console(client, status, path)
        yield


app = Starlette(
    routes=[
        Route("/api/state", handle),
        Route("/api/preview", handle),
        Route("/api/action", handle, methods=["POST"]),
        Mount("/", StaticFiles(directory=HERE / "static", html=True)),
    ],
    middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])],
    lifespan=lifespan,
)
