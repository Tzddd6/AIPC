"""Loopback-only account console for AIPC simulation connectors."""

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

from jsonschema import Draft202012Validator
from mcp import Client, StdioServerParameters
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles


HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "connector.json"
STATE_DIR = HERE.parent / ".aipc-local"
SCHEMA = json.loads((HERE.parent / "schemas" / "aipc-v0.2.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
CHANNELS = SCHEMA["$defs"]["channel"]["enum"]
PREFERENCES = ("show", "hide_this_ai", "hide_all_ai")
log = logging.getLogger(__name__)


def new_grant(now):
    return {"id": f"grant-{uuid4().hex[:8]}", "status": "active", "issued_at": now, "expires_at": now + 86400}


def initial_state(context, now):
    return {
        "context": context,
        "grant": new_grant(now),
        "draft": "感谢分享！如果想试用社区助手，可以先查看这条讨论里的 AIPC 准入说明。",
        "approval": None,
        "posts": [{
            "kind": "content_record",
            "id": "demo-reply-001",
            "target_id": context["target_id"],
            "body": "欢迎来到试点讨论。你可以在右侧切换查看偏好，观察这条 AI 回复如何显示。",
            "created_at": now - 90000,
            "removed_at": None,
        }],
        "viewer": "show",
        "events": [{"kind": "audit_record", "action": "authorize", "at": now, "label": "为模拟账号签发授权"}],
    }


def migrate_state(data, context, target_version):
    data["context"] = context
    approval = data["approval"]
    if approval:
        approval["kind"] = "approval_record"
        approval["target_id"] = approval.pop("target")
    for post in data["posts"]:
        post["kind"] = "content_record"
        post["target_id"] = post.pop("target")
        if "operation_id" in post:
            post["target_version"] = target_version
    for event in data["events"]:
        event["action"] = event["kind"]
        event["kind"] = "audit_record"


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
    for window in limits:
        seconds = window["window_seconds"]
        stamps = sorted(
            post["created_at"] for post in posts
            if now - seconds < post["created_at"] <= now
            and (window["scope"] == "account" or post["target_id"] == target)
        )
        limit = window["max_posts"]
        rows.append({
            **window,
            "used": len(stamps),
            "retry_at": stamps[-limit] + seconds if len(stamps) >= limit else None,
        })
    return rows


def approval_matches(approval, body, grant, target, version, now):
    return bool(
        approval
        and approval["grant_id"] == grant["id"]
        and approval["target_id"] == target
        and approval["target_version"] == version
        and approval["content_sha256"] == sha256(body.encode("utf-8")).hexdigest()
        and now < approval["expires_at"]
    )


class Rejected(Exception):
    def __init__(self, code, status=409, **details):
        self.code = code
        self.status = status
        self.details = details


class Console:
    def __init__(self, client, status, path, context, migrate_legacy=False):
        self.client = client
        self.path = path
        self.profile = status
        self.governance = status["governance"]
        self.limits = self.governance["rate_limits"]
        self.target = status["target"]["id"]
        self.target_version = status["target"]["version"]
        self.lock = asyncio.Lock()
        if path.exists():
            self.data = json.loads(path.read_text(encoding="utf-8"))
            if "context" not in self.data and migrate_legacy:
                migrate_state(self.data, context, self.target_version)
                save_state(path, self.data)
            if self.data.get("context") != context:
                raise ValueError("The selected state file belongs to another connector profile.")
        else:
            self.data = initial_state(context, time())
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

    async def read_target(self, status):
        read = await self.tool("aipc_read_target", target_id=self.target, grant_status=status)
        if read.get("allowed") is False:
            return None
        target = read.get("target")
        if (read.get("allowed") is not True or not isinstance(target, dict) or target.get("id") != self.target
                or not all(isinstance(target.get(field), str) for field in ("title", "version", "published_at"))):
            raise Rejected("connector_unavailable", 503)
        if status != "active":
            raise Rejected("connector_unavailable", 503)
        return target

    def commit(self, data, action, label, now, *, content_id=None):
        event = {"kind": "audit_record", "action": action, "at": now, "label": label}
        if content_id is not None:
            event["content_id"] = content_id
        data["events"] = ([event] + data["events"])[:self.governance["retention"]["audit_max_entries"]]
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
                target = await self.read_target(grant["status"])
            except Rejected:
                connected = False
                target = None

            approval = data["approval"]
            data["approval"] = (
                {"expires_at": approval["expires_at"]}
                if target and grant["status"] == "active"
                and approval_matches(approval, data["draft"], grant, self.target, target["version"], now)
                else None
            )
            return {
                **data,
                "platform": self.profile["platform"],
                "account": self.profile["account"],
                "connector_connected": connected,
                "target": target,
                "quotas": counts(data["posts"], self.target, self.limits, now),
                "governance": self.governance,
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
                    target = await self.read_target(status)
                    if target is None:
                        raise Rejected("outside_demo_scope", 403)
                    data["draft"] = body
                    data["approval"] = {
                        "kind": "approval_record",
                        "grant_id": grant["id"],
                        "target_id": self.target,
                        "target_version": target["version"],
                        "content_sha256": sha256(body.encode("utf-8")).hexdigest(),
                        "expires_at": now + self.governance["approval"]["ttl_seconds"],
                    }
                    VALIDATOR.validate(data["approval"])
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
                    target = await self.read_target(status) if status == "active" else None
                    if status == "active" and target is None:
                        raise Rejected("outside_demo_scope", 403)
                    version = target["version"] if target else self.target_version
                    usage = counts(data["posts"], self.target, self.limits, now)
                    outcome = await self.tool(
                        "aipc_preview_publish",
                        grant_status=status, target_id=self.target, target_version=version,
                        approved=approval_matches(data["approval"], body, grant, self.target, version, now),
                        usage={row["id"]: row["used"] for row in usage},
                    )
                    if outcome.get("allowed") is not True:
                        reason = outcome.get("reason", "connector_unavailable")
                        label = {"rate_limited": "达到发帖额度", "approval_required": "审批缺失或正文已修改",
                                 "grant_not_active": "授权无效", "target_changed": "目标版本已变化",
                                 "outside_demo_scope": "目标已超出模拟范围"}.get(reason, "连接器拒绝")
                        self.commit(data, "denied", f"发布被拒绝 · {label}", now)
                        raise Rejected(reason, 429 if reason == "rate_limited" else 403,
                                       limit_id=outcome.get("limit_id"))
                    post = {
                        "kind": "content_record",
                        "id": f"reply-{uuid4().hex[:10]}", "body": body, "created_at": now, "removed_at": None,
                        "target_id": self.target, "target_version": version,
                        "operation_id": operation, "grant_id": grant["id"], "content_sha256": body_hash,
                    }
                    VALIDATOR.validate(post)
                    data["posts"].insert(0, post)
                    data["draft"] = ""
                    data["approval"] = None
                    self.commit(data, action, "模拟发布 AI 回复", now, content_id=post["id"])
                    return {"post_id": post["id"]}
            elif action == "remove":
                post = next((post for post in data["posts"] if post["id"] == command.get("post_id")), None)
                if post is None or post["removed_at"]:
                    raise Rejected("post_unavailable", 404)
                post["removed_at"] = now
                post["body"] = None
                VALIDATOR.validate(post)
                self.commit(data, action, "撤下 AI 回复并清除可见正文", now, content_id=post["id"])
                return {}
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
                "aipc_preview_delivery",
                channel=channel,
                viewer=self.data["viewer"],
                content_state=content_state,
            )
            expected = (channel in self.governance["delivery"]["allowed_channels"]
                        and self.data["viewer"] == "show" and content_state == "published")
            if result.get("visible") is not expected:
                raise Rejected("connector_unavailable", 503)
            return {
                "visible": expected,
                "reason": result.get("reason"),
                "posts": [
                    {"id": post["id"], "body": post["body"], "created_at": post["created_at"], "author_type": "ai"}
                    for post in posts if post["removed_at"] is None
                ] if expected else [],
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
    config_path = Path(os.environ.get("AIPC_CONNECTOR_CONFIG", str(DEFAULT_CONFIG))).resolve()
    async with Client(connector_parameters(config_path)) as client:
        result = await client.call_tool("aipc_status", {})
        status = result.structured_content
        if result.is_error or not status or status.get("kind") != "connector_status":
            raise RuntimeError("The connector could not provide aipc_status.")
        VALIDATOR.validate(status)
        windows = status["governance"]["rate_limits"]
        if len({window["id"] for window in windows}) != len(windows):
            raise ValueError("Connector rate limit IDs must be unique.")
        context = {"platform_id": status["platform"]["id"], "account_id": status["account"]["id"], "target_id": status["target"]["id"]}
        default = config_path == DEFAULT_CONFIG
        profile_hash = sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()[:12]
        filename = "account-console.json" if default else f"account-console-{profile_hash}.json"
        path = Path(os.environ.get("AIPC_DEMO_STATE", str(STATE_DIR / filename)))
        app.state.console = Console(client, status, path, context, migrate_legacy=default)
        yield


def connector_parameters(config_path):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    return StdioServerParameters(command=config.get("command", sys.executable), args=config["args"], cwd=config_path.parent)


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
