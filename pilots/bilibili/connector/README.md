# B 站试点 MCP 连接器

这是 AIPC 的本地模拟连接器。它通过 MCP 标准输入输出提供一条虚构稿件和一条虚构 AI 回复。服务器只读取内置数据并评估调用方提供的模拟状态，不保存计数、注册账号或连接 B 站。

[通用管理台](../../../console/README.md)通过 [v0.2 MCP 工具](../../../spec/aipc-v0.2.md#mcp-工具)读取 [B 站试点配置](profile.json)。下面的 B 站工具名继续供现有 Skill 使用。

## 本地运行

以下命令在仓库根目录运行，需要 Python 3.11 或更新版本。

```powershell
$aipcEnv = Join-Path $env:TEMP 'aipc-bilibili-venv'
py -3 -m venv $aipcEnv
$aipcPython = Join-Path $aipcEnv 'Scripts\python.exe'
& $aipcPython -m pip install -r pilots/bilibili/connector/requirements.txt
```

在支持本地 MCP 的客户端中，服务器命令使用上述环境的 `python.exe` 绝对路径，参数使用 `pilots/bilibili/connector/server.py` 的绝对路径。例如，支持 `mcpServers` JSON 格式的客户端可使用下面的配置，把 `command` 改为实际环境路径。

```json
{
  "mcpServers": {
    "aipc-bilibili-pilot": {
      "command": "C:/path/to/aipc-bilibili-venv/Scripts/python.exe",
      "args": ["D:/AIPC/pilots/bilibili/connector/server.py"]
    }
  }
}
```

## 工具

| 工具 | 用途 |
| --- | --- |
| `get_bilibili_pilot_status` | 查看模拟状态、样例稿件 ID 和回复配额 |
| `read_bilibili_demo_submission` | 在模拟授权有效时读取样例稿件的标识、标题和发布时间 |
| `preview_bilibili_demo_publish` | 用模拟的审批及已发数量检查授权、频率和讨论串额度 |
| `preview_bilibili_demo_delivery` | 根据内容状态、分发渠道和查看者屏蔽偏好预览回复 |

例如，用 `demo-video-001` 和 `active` 调用读取工具。然后把授权改为 `revoked`，预期结果为 `grant_not_active`。用 `published`、`thread` 和 `show` 调用分发预览可看到带 AI 标签的样例回复。把查看偏好改为 `hide_this_ai`，或渠道改为 `notification`，预期不返回正文。

[试点 Skill](../skills/bilibili-pilot/SKILL.md) · [公开来源与许可证](../upstream-references.md)
