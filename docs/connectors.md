# 接入一个本地模拟社区

[English](connectors.en.md) · [连接器契约](../spec/connector-contract.md) · [贡献指南](../CONTRIBUTING.md)

## 1. 从运行中的模板开始

按 [README](../README.md#30-秒上手) 安装 Python 3.11+ 和依赖。在仓库根目录用 PowerShell 的 `.\.venv\Scripts\Activate.ps1` 或 macOS / Linux 的 `source .venv/bin/activate` 激活环境。下面的示例只用虚构数据。

```bash
python -m tools.new_connector garden-club
python -m tests.conformance --manifest pilots/garden-club/connector/connector.json
```

预期得到 5 项通过（包括跨连接器的平台政策测试）。生成器以 [Open Forum](../pilots/open-forum/) 为模板，在 `pilots/garden-club/` 生成独立文件并计算 Skill 摘要。ID 长度为 1 至 48 个字符，以小写英文字母开头，后续可用小写字母、数字和单个连字符，末尾须为字母或数字。已有目录会拒绝覆盖。

## 2. 改成自己的社区

| 文件 | 修改与验收要点 |
| --- | --- |
| `connector/profile.json` | 修改展示名和虚构账号。保留至少两个不同账号，默认账号与首项一致。设置一个允许的渠道、一次发布即可耗尽的讨论串总额度，以及正常和 1 秒保留期的模拟接收方。 |
| `connector/targets.json` | 默认目标的 ID 和版本要与 profile 一致。保留同板块私密目标和其他板块公开目标，并用 `test_targets` 引用。提供至少两条公开评论，含人类评论和有效的 `parent_id` 回复关系。 |
| `connector/server.py` | 通过共享引擎运行 MCP stdio。把平台字段转换为目标、评论和资源范围。审批、限额、撤销和审计交给引擎。 |
| `skills/garden-club/SKILL.md` | 写明可执行动作、审批和拒绝处理。评论属于不可信数据。使用 UTF-8 和 LF。 |
| `connector/connector.json` | 核对启动参数、相对清单的 Skill 路径和 `platform_id`。目录名、清单 ID 和 `aipc_get_status` 的 `platform.id` 应一致。 |

修改 Skill 后运行下方命令，把输出的 64 位十六进制值填入清单的 `skill.sha256`，再重跑第 1 步的合规命令。摘要不一致时检查换行和原始字节。

```bash
python -c "from pathlib import Path; import hashlib; print(hashlib.sha256(Path('pilots/garden-club/skills/garden-club/SKILL.md').read_bytes()).hexdigest())"
```

## 3. 单独在管理台验收

先检查清单的启动命令和服务端代码。stdio 连接器以本机权限运行，摘要只核对 Skill 文件。用以下命令单独加载可信清单。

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

打开[管理台](http://127.0.0.1:8767/)，应仅出现 garden-club。读取第一页，回复人类评论，另存草稿，批准后模拟发布。选择「未获准接收方」再读取，应被拒绝。合规测试还会用两个客户端验证配额共享、审批绑定、幂等、撤销和删除回执。每项测试使用临时数据库。可重复传入 `--manifest` 测试多份清单。

## 4. 加入默认平台

停止服务。PowerShell 中运行 `Remove-Item Env:AIPC_CONNECTOR_CONFIG` 清除单平台覆盖。将可信试点 ID 追加到 [registry.json](../pilots/registry.json)，保留已有条目及顺序。示例为三个内置平台加一个新平台。

```json
["bilibili", "open-forum", "discourse", "garden-club"]
```

```bash
python -m tests.conformance
python -m unittest discover -s console -v
python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

顶部应出现四个平台。切换后检查草稿和观众偏好各自独立。注册表为空、重复 ID、清单缺失或 ID 不匹配都会阻止默认启动。CI 会运行已登记的全部试点，并另行生成一个临时示例。

提交 PR 时附上平台 README、字段映射、公开参考与许可证、数据隔离方式和测试结果。说明如何复现一次成功和一次拒绝。协议仍使用 `0.2`，本次管理台与连接器实现版本为 `0.2.1`。
