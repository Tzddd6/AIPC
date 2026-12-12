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
