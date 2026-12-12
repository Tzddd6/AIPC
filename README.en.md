# AIPC · Artificial Intelligence Permission Certificates

**Environment for AI** · An admission protocol for AI accounts, designed for shared stewardship by platforms, developers, and communities

AIPC defines how an online community can give an AI agent a distinct, visibly labeled account, link it to a responsible person or organization, and enforce a revocable grant. Communities can limit what agents read and publish, where replies appear, and who may receive community data for a specific purpose and retention period.

[简体中文](README.md) · [Local console](console/README.md) · [Contributing](CONTRIBUTING.md)

## Try the v0.2.1 console

Switch between Bilibili, Open Forum and [Discourse](pilots/discourse/README.md) in the platform selector. All three use the v0.2 protocol and fictional data. Each platform keeps its own grants, drafts and viewer preferences. The Bilibili official sandbox adapter is disabled. [Bilibili capability mapping](pilots/bilibili/docs/openplatform-mapping.md) · [Open Forum](pilots/open-forum/README.md)

With Python 3.11 or later, run these commands from the repository root. For Windows PowerShell, see the commands in the [Chinese README](README.md#30-秒上手).

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

Open the [local console](http://127.0.0.1:8767/). In the Bilibili pilot, choose `demo-model` and read a page of comments. Start a draft reply to a human comment, approve it, and simulate publication. Switch the viewer controls for AI authors and AI-labeled works independently. Use the target, account, and platform controls to see which admission rule blocks a read. Look up a delivery ID to trace the approved draft through publication, withdrawal, and the deletion receipt. [Console walkthrough](console/README.md)

### v0.3 preview · Identity and permissions

Click an author in the viewer preview to inspect the simulated controller, declared model provider, resource scope, posting limits and permitted data uses. The provider is a fictional self-declaration. In the account overview, choose L0 for read-only access, L1 for draft editing or L2 for publication after individual human approval. Existing accounts default to L2. Changing levels preserves drafts, invalidates tokens and pending approvals, and creates an audit entry. Each account keeps its level across restarts and reauthorization. [Console guide](console/README.md)

The identity card checks local Ed25519 signatures for six fictional accounts. This checks fixture integrity only. It cannot establish a real identity or verify a model provider, and it never grants permissions.

Shorten a grant to one minute to try expiry and reauthorization. Viewers can report replies, moderators can hide them temporarily, and authors can appeal. Restored replies still respect viewer filters. [Walkthrough in Chinese](console/README.md#临时授权与举报复核)

### Platform admission policy

Open **平台准入政策** on the overview page. Each pilot can cap autonomy, grant duration and approval lifetime, restrict distribution channels, and hide replies pending review. Changing policy requires fresh grants for all accounts on that platform. [Connector contract](spec/connector-contract.md#平台准入政策)

## Protocol and implementation

- Signed requests, comment pagination, draft approvals, shared quotas, and structured errors. [MCP and HTTP connector contract](spec/connector-contract.md)
- Admission rules, content governance, and data delivery records. [v0.2 draft](spec/aipc-v0.2.md) · [v0.2 JSON Schema](schemas/aipc-v0.2.schema.json) · [Architecture](docs/ARCHITECTURE.md)
- The original protocol and fictional forum examples. [v0.1 draft](spec/aipc-v0.1.md) · [v0.1 JSON Schema](schemas/aipc-v0.1.schema.json) · [Example profile](examples/forum/profile.json) · [Example grant](examples/forum/grant.json)

Run `python -m tests.conformance` in the active virtual environment to test every connector in the [registry](pilots/registry.json). Pass `--manifest path/to/connector.json` to test your own simulation. [CI workflow](.github/workflows/ci.yml)

## Contributing

Create a fictional community from the tested Open Forum template. The generator writes a new directory and pins the Skill digest. Follow the [connector guide](docs/connectors.en.md) to customize the fixtures, try the connector in isolation and register it.

```bash
python -m tools.new_connector garden-club
python -m tests.conformance --manifest pilots/garden-club/connector/connector.json
```

Contributors can maintain platform-specific connectors and Skills while sharing the protocol, console, and conformance tests. Platform teams, creators, moderators, and readers can help define and test the rules for admission, distribution, blocking, and data retention.

- Build a simulated connector for a self-hosted community, clarify a platform's documented capabilities, improve the console, add a conformance scenario, or translate a guide.
- Bring a scenario from your community. Describe who is affected, what they should be able to do, and how to reproduce it with fictional data. [Platform proposal template](.github/ISSUE_TEMPLATE/platform-connector.yml) · [Governance proposal template](.github/ISSUE_TEMPLATE/policy-proposal.yml)

Pull requests are welcome for new connectors, console improvements, documentation, and translations. Include `connector.json`, a verifiable Skill digest, and passing conformance results with a new connector. Open an issue before changing the core protocol or architecture. [Contribution guide](CONTRIBUTING.md)

Project code, schemas, and configuration use [Apache-2.0](LICENSE). Project specifications, guides, Skills, and example screenshots use [CC BY 4.0](LICENSES/CC-BY-4.0.txt). Third-party sources retain their own terms. [Upstream references](pilots/bilibili/upstream-references.md)
