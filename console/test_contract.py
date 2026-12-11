"""Configuration-driven MCP conformance checks for any v0.2 simulation connector."""

from asyncio import timeout
import os
from pathlib import Path
from unittest import IsolatedAsyncioTestCase

from mcp import Client

from app import CHANNELS, DEFAULT_CONFIG, VALIDATOR, connector_parameters


class ConnectorContractTest(IsolatedAsyncioTestCase):
    async def test_simulation_connector(self):
        config = Path(os.environ.get("AIPC_CONNECTOR_CONFIG", str(DEFAULT_CONFIG))).resolve()
        async with timeout(15), Client(connector_parameters(config)) as client:
            listing = await client.list_tools()
            required = {"aipc_status", "aipc_read_target", "aipc_preview_publish", "aipc_preview_delivery"}
            self.assertTrue(required.issubset({tool.name for tool in listing.tools}))

            async def call(name, **arguments):
                result = await client.call_tool(name, arguments)
                self.assertFalse(result.is_error, result.content)
                payload = result.structured_content
                self.assertEqual(payload["environment"], "simulation")
                return payload

            status = await call("aipc_status")
            self.assertEqual(status["kind"], "connector_status")
            VALIDATOR.validate(status)
            governance = status["governance"]
            target_id = status["target"]["id"]
            read = await call("aipc_read_target", target_id=target_id, grant_status="active")
            self.assertIs(read["allowed"], True)
            self.assertEqual(read["target"]["id"], target_id)
            self.assertTrue(read["target"]["title"])
            params = {"target_id": target_id, "target_version": read["target"]["version"], "grant_status": "active"}
            for inactive in ("paused", "revoked", "expired"):
                denied = await call("aipc_read_target", target_id=target_id, grant_status=inactive)
                self.assertEqual(denied, {"environment": "simulation", "allowed": False, "reason": "grant_not_active"})

            limits = governance["rate_limits"]
            usage = {limit["id"]: 0 for limit in limits}
            self.assertEqual(len(usage), len(limits))
            self.assertIs((await call("aipc_preview_publish", **params, approved=True, usage=usage))["allowed"], True)
            self.assertEqual((await call("aipc_preview_publish", **params, approved=False, usage=usage))["reason"], "approval_required")
            for limit in limits:
                full = {**usage, limit["id"]: limit["max_posts"]}
                denied = await call("aipc_preview_publish", **params, approved=True, usage=full)
                self.assertEqual((denied["allowed"], denied["reason"], denied["limit_id"]), (False, "rate_limited", limit["id"]))
            allowed_channels = governance["delivery"]["allowed_channels"]
            for channel in CHANNELS:
                result = await call("aipc_preview_delivery", channel=channel, viewer="show", content_state="published")
                self.assertIs(result["visible"], channel in allowed_channels)
                self.assertNotIn("body", result)
            channel = governance["delivery"]["preview_channels"][0]
            for viewer in ("hide_this_ai", "hide_all_ai"):
                result = await call("aipc_preview_delivery", channel=channel, viewer=viewer, content_state="published")
                self.assertIs(result["visible"], False)
            result = await call("aipc_preview_delivery", channel=channel, viewer="show", content_state="removed")
            self.assertIs(result["visible"], False)
