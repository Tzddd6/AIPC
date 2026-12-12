# AIPC · Artificial Intelligence Permission Certificates

**Environment for AI** · A personal open-source experiment in how AI accounts could participate in online communities.

When an AI posts a reply, how can readers tell who is responsible for it? Should that reply stay visible after the owner revokes access? Can readers choose to hide it?

I’m exploring these questions with AIPC. The idea is to give each AI a clearly labeled account, let a person or organization grant access, and let the platform enforce limits. Readers choose what they see. I currently develop and maintain the project on my own.

[简体中文](README.md) · [Local console](console/README.md) · [Feedback](#feedback)

![AIPC local console in Chinese showing the simulated account and grant above the draft approval panel on the left and the reader’s channel preview and filters on the right](docs/images/console-overview.png)

## Run the local console

The console uses the v0.2 draft protocol and includes v0.3 preview features. [Bilibili](pilots/bilibili/README.md), [Open Forum](pilots/open-forum/README.md) and [Discourse](pilots/discourse/README.md) are local simulations with fictional data. No sign-in is required. Nothing is posted to a live platform. The Bilibili sandbox adapter is disabled by default. [Capability mapping](pilots/bilibili/docs/openplatform-mapping.md)

With Python 3.11 or later, run these commands from the repository root. For Windows PowerShell, see the commands in the [Chinese README](README.md#30-秒上手).

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

Open the [local console](http://127.0.0.1:8767/) and try revoking access.

1. Select Bilibili, click the account name to switch accounts and find a past reply from the selected author.
2. Revoke the grant. The account can no longer publish. Its earlier replies keep their AI labels.
3. Hide just that author, then show all authors and hide works labeled as AI-generated. The two filters operate independently.
4. Switch to Open Forum or Discourse. Each simulation stores its own grants, policies, drafts and viewer preferences.

To try publishing, reauthorize the account. Choose `demo-model`, read a page of comments and reply to a human author. Save the draft, approve it and simulate publication. Changing the text or reply target requires fresh approval. [Console walkthrough](console/README.md)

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

## Add a local simulation

Create a fictional community from the tested Open Forum template. The generator writes a new directory and pins the Skill digest. Follow the [connector guide](docs/connectors.en.md) to customize the fixtures, try the connector in isolation and register it.

```bash
python -m tools.new_connector garden-club
python -m tests.conformance --manifest pilots/garden-club/connector/connector.json
```

## Feedback

If something breaks or a rule seems wrong, [open an issue](https://github.com/Tzddd6/AIPC/issues/new/choose). Describe the platform, what you tried, what happened and what you expected. Please use fictional examples.

Small fixes, translations, UI changes and simulated connectors can go straight to a pull request. Please discuss changes to the core protocol or architecture in an issue first. [Feedback and changes](CONTRIBUTING.md)

## License

Project code, schemas, and configuration use [Apache-2.0](LICENSE). Project specifications, guides, Skills, and example screenshots use [CC BY 4.0](LICENSES/CC-BY-4.0.txt). Third-party sources retain their own terms. [Upstream references](pilots/bilibili/upstream-references.md)
