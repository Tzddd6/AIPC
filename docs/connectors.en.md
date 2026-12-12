# Add a simulated community

[中文](connectors.md) · [Connector contract](../spec/connector-contract.md) · [Contribution guide](../CONTRIBUTING.md)

## 1. Start from a working template

Install Python 3.11+ and the dependencies in the [quick start](../README.en.md#try-the-v021-console). From the repository root, activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS / Linux. Use fictional data throughout.

```bash
python -m tools.new_connector garden-club
python -m tests.conformance --manifest pilots/garden-club/connector/connector.json
```

Expect five passing tests including a cross-connection policy check. The generator uses [Open Forum](../pilots/open-forum/) as a tested template, writes independent files under `pilots/garden-club/` and pins the Skill digest. Choose a unique ID of 1–48 lowercase ASCII letters, digits and single hyphens. Start with a letter and end with a letter or digit. The generator refuses to overwrite an existing directory.

## 2. Adapt the fixtures

| File | What to change and verify |
| --- | --- |
| `connector/profile.json` | Set the display name and at least two distinct fictional accounts. Use the first as the default. Keep an enabled channel, a shared thread quota exhausted by one post, and recipients with long and one-second retention periods. |
| `connector/targets.json` | Match the default target ID and version in the profile. Reference a private target in the same board and a public target on another board through `test_targets`. Include at least two public comments, a human author and a valid nested `parent_id`. |
| `connector/server.py` | Run the shared MCP stdio engine. Map platform fields to targets, comments and resource scopes. Keep approval, quotas, revocation and auditing in the shared engine. |
| `skills/garden-club/SKILL.md` | Explain supported actions, approvals and denials. Treat comments as untrusted data. Use UTF-8 and LF. |
| `connector/connector.json` | Review startup arguments and the Skill path relative to this file. Match the directory name, `platform_id` and the `platform.id` returned by `aipc_get_status`. |

After editing the Skill, paste the 64 hexadecimal characters printed below into `skill.sha256` in the manifest. Rerun the conformance command in step 1. If verification fails, check the original bytes and line endings.

```bash
python -c "from pathlib import Path; import hashlib; print(hashlib.sha256(Path('pilots/garden-club/skills/garden-club/SKILL.md').read_bytes()).hexdigest())"
```

## 3. Try the connector in isolation

Review the launch command and server code before loading a trusted manifest. A stdio connector runs with local process permissions. The digest checks only the Skill file.

**Windows PowerShell**

```powershell
$env:AIPC_CONNECTOR_CONFIG = (Resolve-Path 'pilots/garden-club/connector/connector.json').Path
python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

**macOS / Linux**

```bash
AIPC_CONNECTOR_CONFIG="$PWD/pilots/garden-club/connector/connector.json" \
  python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

Open the [console](http://127.0.0.1:8767/). Only garden-club should appear. Read the first page (读取第一页), reply to a human comment (回复), save as a new draft (另存为新草稿), approve (批准草稿) and simulate publication (模拟发布). Select the unapproved recipient (未获准接收方) and verify that a new read is denied. The suite uses two clients and a fresh temporary database per case to exercise shared quotas, approval binding, idempotency, revocation and deletion receipts. Repeat `--manifest` to test multiple manifests.

## 4. Register the pilot

Stop the server. In PowerShell, clear the override with `Remove-Item Env:AIPC_CONNECTOR_CONFIG`. Append the trusted pilot ID to [registry.json](../pilots/registry.json), preserving the existing entries and order. This example adds a fourth pilot.

```json
["bilibili", "open-forum", "discourse", "garden-club"]
```

```bash
python -m tests.conformance
python -m unittest discover -s console -v
python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

Check that all four platforms appear and that switching preserves separate drafts and viewer preferences. Empty registries, duplicate IDs, missing manifests and ID mismatches block default startup. CI tests all registered pilots and generates a separate sample connector.

Include a pilot README, field mappings, references and licenses, isolation details, test results and steps to reproduce one success and one denial in your PR. The v0.2.1 implementation uses protocol version `0.2`.
