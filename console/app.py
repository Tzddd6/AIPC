"""Loopback web UI for AIPC simulation connectors."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from math import ceil
import os
from pathlib import Path
import sys
from time import time

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from aipc_core.adapters import connect
from aipc_core.auth import LocalSigner
from aipc_core.constraints.identity import verify_identity
from aipc_core.errors import Problem
from aipc_core.registry import registered_manifests
from aipc_core.validation import ROOT, VALIDATORS, load_manifest


VALIDATOR = VALIDATORS["0.2"]


class Backend:
    def __init__(self, profile, connector):
        self.profile = profile
        self.connector = connector
        self.signer = LocalSigner()
        self.tokens = {}

    async def call(self, name, args=None, authorization=None):
        try:
            async with asyncio.timeout(10):
                return await self.connector.call(name, args, authorization)
        except Problem:
            raise
        except Exception:
            raise Problem("authorization_unavailable") from None

    async def issue(self, snapshot, ttl=300):
        account = snapshot["account"]["id"]
        grant = snapshot["grant"]["id"]
        result = await self.call("aipc_issue_token", {
            "account_id": account, "grant_id": grant, "public_key": self.signer.public_key, "ttl": ttl,
        })
        self.tokens[account] = {**result, "grant_id": grant}
        return {key: result[key] for key in ("fingerprint", "expires_at")}

    async def protected(self, name, snapshot, args):
        account = snapshot["account"]["id"]
        token = self.tokens.get(account)
        if not token or token["grant_id"] != snapshot["grant"]["id"] or time() >= token["expires_at"]:
            await self.issue(snapshot)
            token = self.tokens[account]
        auth = self.signer.sign(self.profile["platform"]["id"], name, token["token"], args)
        return await self.call(name, args, auth)

    async def action(self, account, command):
        action = command.get("action")
        snapshot = await self.call("aipc_snapshot", account)
        target = self.profile["target"]
        if action == "issue_token":
            return await self.issue(snapshot, command.get("ttl", 300))
        if action == "list_comments":
            args = {"target_id": target["id"], "purpose": command.get("purpose", "task_execution"),
                    "recipient": command.get("recipient"), "cursor": command.get("cursor"),
                    "page_size": command.get("page_size", 2)}
            return await self.protected("aipc_list_comments", snapshot, args)
        if action in ("read", "publish", "preview_publish"):
            if action == "read":
                args = {"target_id": target["id"], "data_category": "public_thread_text",
                        "purpose": command.get("purpose", "task_execution"), "recipient": command.get("recipient")}
                return await self.protected("aipc_read_target", snapshot, args)
            args = {key: command.get(key) for key in ("body", "operation_id", "parent_id")}
            if "draft_id" in command:
                args["draft_id"] = command["draft_id"]
            current_target = snapshot["target"] or target
            args.update(target_id=current_target["id"], target_version=command.get("target_version", current_target["version"]))
            return await self.protected("aipc_publish" if action == "publish" else "aipc_preview_publish", snapshot, args)
        if action == "record_deletion":
            return await self.call("aipc_record_data_deletion", {
                "delivery_id": command.get("delivery_id"), "recipient": command.get("recipient"),
            })
        result = await self.call("aipc_manage", {**command, **account})
        if action == "set_platform_policy" and result["changed"]:
            self.tokens.clear()
        if action in ("authorize", "pause", "resume", "revoke", "set_autonomy", "shorten_grant"):
            self.tokens.pop(snapshot["account"]["id"], None)
        return result


@asynccontextmanager
async def lifespan(app):
    specific = os.environ.get("AIPC_CONNECTOR_CONFIG")
    manifests = (Path(specific),) if specific else registered_manifests()
    app.state.backends = {}
    async with AsyncExitStack() as stack:
        for path in manifests:
            manifest = load_manifest(path)
            connection = await stack.enter_async_context(connect(path, os.environ.get("AIPC_STORE")))
            status = await connection.call("aipc_get_status")
            VALIDATOR.validate(status)
            platform = status["platform"]["id"]
            if status["kind"] != "connector_status" or platform != manifest["platform_id"] or platform in app.state.backends:
                raise ValueError("Unexpected platform, status or duplicate manifest")
            app.state.backends[platform] = Backend(status, connection)
        yield


def public_identity(snapshot):
    """Expose the simulated author's declarations without private console state."""
    account = snapshot["account"]
    grant = snapshot["grant"]
    status = grant["status"]
    if status == "active" and grant["policy_version"] != snapshot["policy_version"]:
        status = "policy_changed"
    return {
        "platform": snapshot["platform"]["name"],
        "verification": verify_identity(snapshot["platform"], account),
        "expires_at": grant["expires_at"],
        "account_id": account["id"], "name": account["name"], "controller": account["controller"],
        "model_provider": account.get("model_provider"),
        "level": snapshot.get("autonomy_level"), "status": status,
        "target_admitted": snapshot["target"] is not None,
        "resources": grant["resources"],
        "limits": [{"label": row["label"], "max_posts": row["max_posts"]} for row in snapshot["quotas"]],
        "data_uses": [
            {key: rule[key] for key in ("recipient", "purpose", "data_category", "retention_seconds")}
            for rule in grant["data_uses"]
        ],
    }


def json_response(data, status=200, headers=None, media_type="application/json"):
    return JSONResponse(data, status_code=status, media_type=media_type, headers={"Cache-Control": "no-store", **(headers or {})})


async def handle(request: Request):
    backends = request.app.state.backends
    try:
        command = {}
        if request.method == "POST":
            base_url = str(request.base_url).rstrip("/")
            if (request.headers.get("origin", base_url) != base_url
                    or request.headers.get("content-type", "").split(";", 1)[0] != "application/json"):
                raise Problem("invalid_request")
            try:
                command = await request.json()
            except (ValueError, UnicodeError):
                raise Problem("invalid_request") from None
            if not isinstance(command, dict):
                raise Problem("invalid_request")
        platform = command.pop("platform", None) or request.query_params.get("platform") or next(iter(backends))
        if not isinstance(platform, str) or platform not in backends:
            raise Problem("not_found")
        backend = backends[platform]
        account_id = command.pop("account_id", None) or request.query_params.get("account")
        account = {"account_id": account_id} if account_id is not None else {}
        if request.method == "POST":
            return json_response(await backend.action(account, command))
        if request.url.path == "/api/preview":
            return json_response(await backend.call("aipc_preview_delivery", {"channel": request.query_params.get("channel", "thread")}))
        if request.url.path == "/api/audit":
            args = {key: request.query_params[key] for key in ("operation_id", "delivery_id") if key in request.query_params}
            return json_response(await backend.call("aipc_query_audit", args))
        snapshot = await backend.call("aipc_snapshot", account)
        if request.url.path == "/api/identity":
            return json_response(public_identity(snapshot))
        return json_response({
            **snapshot, "connector_connected": True, "skill_verified": True,
            "capabilities": backend.profile["capabilities"],
            "platforms": [item.profile["platform"] for item in backends.values()],
        })
    except Problem as error:
        document = error.document()
        headers = error.headers
        if "retry_at" in document:
            headers = {**headers, "Retry-After": str(max(1, ceil(document["retry_at"] - time())))}
        return json_response({"error": error.code, **document}, error.status, headers, "application/problem+json")


app = Starlette(
    routes=[
        Route("/api/state", handle),
        Route("/api/identity", handle),
        Route("/api/preview", handle),
        Route("/api/audit", handle),
        Route("/api/action", handle, methods=["POST"]),
        Mount("/", StaticFiles(directory=HERE / "static", html=True)),
    ],
    middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])],
    lifespan=lifespan,
)
