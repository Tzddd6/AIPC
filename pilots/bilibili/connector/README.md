# B 站本地模拟连接器

该试点使用虚构稿件、两个独立 AI 账号和模拟数据接收方。与[开源示例论坛](../../open-forum/README.md)共用 [核心引擎](../../../aipc_core/)，各平台状态在 SQLite 中独立命名。

[通用管理台](../../../console/README.md)读取[连接器清单](connector.json)并启动 MCP stdio 进程。[连接器契约](../../../spec/connector-contract.md)列出了标准工具，受保护请求须带绑定本地密钥的短期令牌和签名。`profile.json` 描述数据用途、治理规则及模拟能力。`targets.json` 提供获准、跨板块和私密目标。

在仓库根目录验证本连接器：

~~~powershell
.\.venv\Scripts\python.exe -m tests.conformance --manifest pilots/bilibili/connector/connector.json
~~~

如需单独启动本机 HTTP 参考适配器，可运行 `.\.venv\Scripts\python.exe pilots/bilibili/connector/server.py --http 8771`。HTTP 的管理工具用于可信本机模拟。

旧版 `get_bilibili_pilot_status`、`read_bilibili_demo_submission`、`preview_bilibili_demo_publish`、`preview_bilibili_demo_delivery` 仍可调用。它们只提供静态样例和旧式预览。实际本地治理状态通过标准工具访问。

[新版 Skill](../skills/bilibili-pilot/SKILL.md) · [上游参考与许可](../upstream-references.md)
