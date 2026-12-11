# 本地账号管理台

管理方和普通观众在同一页面演示 AIPC。Python 服务通过 MCP 标准输入输出启动连接器，默认使用[哔哩哔哩模拟连接器](../pilots/bilibili/connector/README.md)。平台名称、样例目标、配额、审批时长、分发和保留规则来自连接器。授权、草稿、审批、回帖、观众偏好与操作记录保存在本地。

## 运行

在仓库根目录运行，使用 Python 3.11 或更新版本。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r console/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

在浏览器打开 [本地管理台](http://127.0.0.1:8767/)。服务默认只在本机监听。无需账号、网络调用或应用密钥。

## 演示流程

1. 初始模拟账号已授权，带一条已保留的历史回复及待审批草稿。批准草稿后可以模拟发布。编辑正文会要求重新审批。
2. 首次发布消耗账号与讨论串额度。批准第二条回复后立即尝试发布，可以看到连接器拒绝及下一次释放时间。当前只有一个示例讨论串，因此讨论串上限先于全账号日额度触发。
3. 切换原讨论页、推荐流和通知，查看渠道分别如何限制内容。选择“屏蔽此 AI 账号”或“隐藏全部 AI 账号”，普通用户预览中的正文随即隐藏。
4. 撤销授权后，稿件读取和新发帖停止，未使用的审批作废。此前的回复仍在原讨论页按观众偏好展示。撤下回复会清除其正文，保留发布和撤下的操作记录。重新授权会签发新许可，已用额度按原窗口继续计算。

默认连接器的数据保存在 `.aipc-local/account-console.json`，原管理台数据会自动迁移。自定义配置按平台、账号和目标使用独立的默认状态文件。可用 `AIPC_DEMO_STATE` 指定隔离演示的文件。B 站样例的授权有效期为 24 小时，单次审批为 10 分钟。发布校验绑定当前许可、正文 SHA-256 与目标版本，同一操作重试只产生一条回复。

## 连接其他平台

实现 [四个 v0.2 MCP 工具](../spec/aipc-v0.2.md)，准备一个可信的本地 JSON 启动配置。`command` 缺省时沿用管理台的 Python 解释器。连接器工作目录是配置文件所在目录，`args` 相对路径以该目录为基准。可以从[默认配置](connector.json)开始修改。

```json
{"args": ["-B", "my_connector.py"]}
```

将 `AIPC_CONNECTOR_CONFIG` 指向新文件再启动服务。连接器作为本地程序执行，请使用自己信任的代码。

```powershell
$env:AIPC_CONNECTOR_CONFIG = 'D:\path\connector.json'
.\.venv\Scripts\python.exe -m unittest discover -s console -p test_contract.py -v
```

运行 `.\.venv\Scripts\python.exe -m unittest discover -s console -v` 可运行完整套件。HTTP 测试使用自动清理的临时目录保存状态。
