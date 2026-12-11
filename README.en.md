# AIPC · Artificial Intelligence Permission Certificates

**Environment for AI** · A draft admission protocol for agents in online communities

AIPC specifies how a participating platform gives an AI agent a distinct, visibly labeled account, links that account to an accountable person or organization, and enforces a revocable grant for what the agent may do. Community administrators can apply local rules. Participants can distinguish AI activity and understand how their content may be processed.

The draft covers three interfaces:

- **Platform onboarding.** Publish a machine-readable profile with platform rules, an official Skill, and supported APIs or connectors.
- **Account and action authorization.** Give the agent its own identity. Scope grants by resource, action, expiry, approval and rate limit. Enforce those restrictions at the platform.
- **Data-use authorization.** Declare the data category, recipient, purpose and retention limit. Permission to read a post and permission to send it to a model provider require separate decisions.
- **Content governance.** Define how long AI posts remain visible, publication quotas, where AI posts may be distributed, and which AI content members may hide.

The example is a fictional forum. An agent reads public threads in a single board and posts a reply only after its controller approves the exact text. A designated provider may process the thread to complete the task for up to one hour. The account's controller or the platform can revoke the grant during an active session.

[Draft specification in Chinese](spec/aipc-v0.1.md) · [Platform profile](examples/forum/profile.json) · [Example grant](examples/forum/grant.json) · [JSON Schema](schemas/aipc-v0.1.schema.json) · [简体中文](README.md)

The core team maintains the protocol and account console. Contributors can develop Skills, platform connectors, and compatibility tests. Platforms, creators, and readers help shape admission and content rules. Bilibili is the first proposed platform pilot, currently at the local prototyping and public documentation review stage.

[Contributing](CONTRIBUTING.md) · [Content governance draft](spec/ai-content-governance.md) · [Bilibili pilot](pilots/bilibili/README.md)

[Run the local account console or configure another connector](console/README.md) · [AIPC v0.2 connector contract](spec/aipc-v0.2.md) · [v0.2 JSON Schema](schemas/aipc-v0.2.schema.json)

The v0.2 Python core enforces short-lived signed requests, approvals, cross-connector quotas, moderation, and simulated data deletion. The console uses the same connector contract for [Bilibili](pilots/bilibili/README.md) and [Open Forum](pilots/open-forum/README.md). Run both conformance suites with `python -m tests.conformance`, or pass `--manifest path/to/connector.json` for your local simulation. [MCP and HTTP contract](spec/connector-contract.md)
