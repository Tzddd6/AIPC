# 本地账号管理台

管理台通过标准连接器操作共享 SQLite 中的模拟授权、审批、回复、观众偏好和数据回执。默认连接哔哩哔哩与开源示例论坛。浏览器不接收原始访问令牌或运行方私钥。

## 启动

在仓库根目录运行，使用 Python 3.11 或更新版本。

~~~powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
~~~

打开[本地管理台](http://127.0.0.1:8767/)。操作只发生在本机。默认持久化文件为 `.aipc-local/aipc.sqlite3`。设置 `AIPC_STORE` 可为各本地连接器指定新的 SQLite 文件。B 站旧版 JSON 在首次使用默认数据库时导入并保留原文件。

## 身份卡与自主权限预览

在账号总览点「查看身份卡与权限」，或在普通用户视图点回复作者。卡片按平台和账号查询，显示虚构管理方、声明的模型提供方、当前状态、授权资源、发布上限和数据使用规则。模型提供方是可选的模拟声明，省略时显示「未声明」。卡片展示的授权范围仍受平台、社区、稿件状态和剩余额度限制。

| 自主权限 | 读取获准内容 | 创建、修改、取消草稿 | 批准与模拟发布 |
| --- | --- | --- | --- |
| L0 只读 | 可以 | 禁止 | 禁止 |
| L1 可写草稿 | 可以 | 可以 | 禁止 |
| L2 逐条审批 | 可以 | 可以 | 发布前必须人工审批 |

先批准一条草稿，再将账号从 L2 调到 L1，检查正文仍在且审批已失效。切到 L0 后只能查看草稿。切回 L2 后重新审批才能发布。旧账号默认 L2，权限按平台和账号保存，重新授权后延续上一次选择。每次实际变更同时作废短期令牌和所有待用审批，记录在「操作记录」中。

本地模拟管理端通过 `aipc_manage` 的 `set_autonomy` 动作提交 `account_id`、`grant_id`、`previous_level` 和 `level`。过期的许可编号或不匹配的旧等级会返回 `grant_changed`。管理台根据 `aipc_snapshot.autonomy_level` 展示选择器。身份卡接口 `/api/identity?platform=discourse&account=discourse-welcome` 只输出展示字段。管理台的两个视角共用本机服务，仅供模拟演练。

## 快速验证三种视角

在**哔哩哔哩**视图，选 `demo-model` 并点击“读取第一页”。点击“下一页”或在一条人类评论旁点击“回复”。填写草稿，用“另存为新草稿”加入队列，然后批准和模拟发布。另存时会关联刚读取的交付，可复制数据面板里的交付 ID 到审计面板追溯。审批后编辑正文或改选父评论时，保存修改并重新批准。

普通用户视图可分别隐藏 AI 账号和带 AI 生成标签的作品。在版主面板切换稿件公开状态、暂停账号或关闭平台准入，然后再次读取评论查看不同级别的拒绝。恢复公开后，旧版本审批仍需重新批准。默认演练稿件带有作品级标签，历史 AI 回复仍可从原讨论渠道预览。

1. 顶部选“开源示例论坛”，切换两个 AI 账号并确认策略版本和 Skill 校验。点击“签发模拟令牌”可查看指纹及到期时间。批准、发布、重试，重复操作会返回同一回复。
2. 在版主面板暂停本讨论串准入，验证交付或新发布被拒绝。打开后可改变 AI 回复政策，并从版主面板撤下回复。
3. 在普通用户面板切换原讨论、搜索和通知。屏蔽当前账号时可继续看到另一个 AI 的历史回复。隐藏全部时不显示 AI 正文。
4. 在数据面板选“未获准接收方”演示拒绝。再选 `demo-model` 交付，撤销许可后记录删除回执。也可选 `short-retention-model`，一秒后自动出现待删除状态。

## 连接其他平台

默认在顶部切换哔哩哔哩、开源示例论坛和 Discourse。也可以通过 `AIPC_CONNECTOR_CONFIG` 单独加载 Discourse 模拟社区，体验主题分页、楼中楼审批和越权拒绝。[Discourse 启动与演练说明](../pilots/discourse/README.md)

按[连接器契约](../spec/connector-contract.md)实现工具，准备一个可信的本地 JSON 清单。stdio 清单相对路径以清单目录为基准，省略 `command` 会使用管理台的 Python。HTTP 仅允许配置本机回环地址。两种方式都核对 Skill 原始字节 SHA-256 和连接器返回的平台 ID。

~~~powershell
$env:AIPC_CONNECTOR_CONFIG = 'D:\path\connector.json'
.\.venv\Scripts\python.exe -m tests.conformance --manifest $env:AIPC_CONNECTOR_CONFIG
~~~

设置变量后按启动指令再次启动管理台，即可独立体验该连接器。默认运行 `python -m tests.conformance` 会按[注册表](../pilots/registry.json)逐个验证试点，每个用例使用独立的临时数据库。[新平台接入指南](../docs/connectors.md)HTTP 合规测试会申请隔离命名空间并在结束后释放，不触碰正常演示数据。
