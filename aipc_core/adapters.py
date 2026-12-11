"""Reference MCP stdio and loopback HTTP adapter for the same engine."""

from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

import httpx2
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Route

from .engine import Engine, LOCAL, PROTECTED
from .errors import Problem
from .migrate import import_legacy_console
from .store import SQLiteStore
from .validation import ROOT, digest, load_manifest


TOOLS = tuple(LOCAL | PROTECTED)
WRITES = {"aipc_manage", "aipc_issue_token", "aipc_publish", "aipc_read_target", "aipc_record_data_deletion", "aipc_introspect"}
TEST_SCOPE = re.compile(r"conformance-[0-9a-f]{32}")
TEST_SCOPE_HEADER = "x-aipc-test-scope"


def demo_engine(directory):
    profile = json.loads((directory / "profile.json").read_text(encoding="utf-8"))
    fixtures = json.loads((directory / "targets.json").read_text(encoding="utf-8"))
    db = Path(os.environ.get("AIPC_STORE", str(ROOT / ".aipc-local" / "aipc.sqlite3")))
    engine = Engine(profile, fixtures, SQLiteStore(db))
    if profile["platform"]["id"] == "bilibili" and "AIPC_STORE" not in os.environ:
        import_legacy_console(engine, ROOT / ".aipc-local" / "account-console.json")
    return engine


def dispatch(engine, name, request, *, scope=None):
    try:
        if not isinstance(request, dict):
            raise Problem("invalid_request")
        result = engine.execute(name, request.get("arguments"), request.get("authorization"), scope=scope)
    except Problem as error:
        return {"environment": "simulation", "problem": error.document()}, error.status, error.headers
    return {"environment": "simulation", **result}, 200, {}


def tool_function(engine, name):
    def call(request: dict[str, Any]) -> dict[str, Any]:
        return dispatch(engine, name, request)[0]
    return call


def server_for(engine, overrides=None):
    overrides = overrides or {}
    server = MCPServer(f"AIPC {engine.profile['platform']['name']}", version="0.2.0")
    for name in TOOLS:
        server.add_tool(
            overrides.get(name) or tool_function(engine, name), name=name,
            annotations=ToolAnnotations(read_only_hint=name not in WRITES, destructive_hint=name == "aipc_manage",
                                        open_world_hint=False, idempotent_hint=name == "aipc_publish"),
        )
    return server


def http_app(engine):
    async def handle(request):
        origin = request.headers.get("origin")
        scope = request.headers.get(TEST_SCOPE_HEADER)
        try:
            if origin is not None and origin != str(request.base_url).rstrip("/"):
                raise ValueError
            if scope is not None and not TEST_SCOPE.fullmatch(scope):
                raise ValueError
            if request.method == "DELETE":
                if scope is None:
                    raise ValueError
                engine.store.delete_namespace(f"{engine.namespace}#{scope}")
                return JSONResponse({"released": True})
            if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
                raise ValueError
            arguments = await request.json()
        except (ValueError, UnicodeError):
            error = Problem("invalid_request")
            return JSONResponse(error.document(), status_code=error.status, media_type="application/problem+json")
        payload, code, headers = dispatch(engine, request.path_params["tool"], arguments, scope=scope)
        return JSONResponse(payload.get("problem", payload), status_code=code,
                            media_type="application/problem+json" if code >= 400 else "application/json",
                            headers={"Cache-Control": "no-store", **headers})

    return Starlette(routes=[Route("/aipc/test-scope", handle, methods=["DELETE"]),
                             Route("/aipc/{tool}", handle, methods=["POST"])],
                     middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])])


def run(engine, server):
    if len(sys.argv) == 3 and sys.argv[1] == "--http":
        import uvicorn
        uvicorn.run(http_app(engine), host="127.0.0.1", port=int(sys.argv[2]))
    else:
        server.run(transport="stdio")


class RemoteProblem(Problem):
    """Machine-readable problem returned by a verified adapter."""

    def __init__(self, document):
        code = document["code"]
        details = {key: value for key, value in document.items() if key not in {"type", "title", "status", "code"}}
        super().__init__(code, **details)
        self.remote_document = document


class Connector:
    def __init__(self, *, stdio=None, http=None, base=None):
        self.stdio, self.http, self.base = stdio, http, base

    async def call(self, name, arguments=None, authorization=None):
        request = {"arguments": arguments or {}}
        if authorization is not None:
            request["authorization"] = authorization
        if self.stdio:
            output = await self.stdio.call_tool(name, {"request": request})
            if output.is_error:
                raise Problem("authorization_unavailable")
            payload = output.structured_content
        else:
            output = await self.http.post(f"{self.base}/aipc/{name}", json=request)
            payload = {"problem": output.json()} if output.is_error else output.json()
        if isinstance(payload, dict) and "problem" in payload:
            raise RemoteProblem(payload["problem"])
        if not isinstance(payload, dict) or payload.get("environment") != "simulation":
            raise Problem("authorization_unavailable")
        return payload


@asynccontextmanager
async def connect(path, store=None):
    path = Path(path).resolve()
    manifest = load_manifest(path)
    if manifest["transport"] == "stdio":
        params = StdioServerParameters(command=manifest.get("command", sys.executable),
                                       args=manifest["args"], cwd=path.parent,
                                       env={"AIPC_STORE": str(Path(store).resolve())} if store else None)
        async with Client(params) as client:
            yield Connector(stdio=client)
    else:
        scope = "conformance-" + digest(str(Path(store).resolve()).encode())[:32] if store else None
        headers = {TEST_SCOPE_HEADER: scope} if scope else {}
        base = manifest["url"].rstrip("/")
        async with httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=10, headers=headers) as client:
            try:
                yield Connector(http=client, base=base)
            finally:
                if scope:
                    response = await client.delete(f"{base}/aipc/test-scope")
                    response.raise_for_status()
