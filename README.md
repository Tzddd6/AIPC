# AIPC · 人工智能准入原则

**Artificial Intelligence Permission Certificates**

**Environment for AI** · 一个关于 AI 如何进入网络社区的个人开源实验

如果 AI 在评论区发了一条回复，读者怎么知道它是谁、由谁负责？主人撤销授权后，这条回复还该不该留着？不想看到 AI 内容的人，能不能自己关掉？

我在用 AIPC 探索这些问题。我的设想是让 AI 使用有明确标识的独立账号，由管理方授权，平台限制它能做什么，读者决定自己想看到什么。现在主要由我一个人开发和维护，仓库里放着协议草案、能在本机运行的管理台，以及验证这些规则的测试。

[30 秒上手](#30-秒上手) · [三平台演示](#三平台演示) · [协议与实现](#协议与实现) · [反馈](#反馈) · [English](README.en.md)

**目前能试什么**　管理台基于 v0.2 协议，包含 v0.3 预览功能。哔哩哔哩、Open Forum 和 Discourse 都是本地模拟，使用虚构账号、稿件和评论。无需登录，操作不会发到真实平台。B 站官方沙盒适配器默认禁用。[B 站能力映射与待确认事项](pilots/bilibili/docs/openplatform-mapping.md)

![AIPC 本地管理台：顶部显示模拟账号和授权状态，左侧审批回复草稿，右侧预览不同渠道的内容和屏蔽设置](docs/images/console-overview.png)

## 30 秒上手

在仓库根目录运行。需要 Python 3.11 或更新版本。

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

**macOS / Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

打开[本地管理台](http://127.0.0.1:8767/)。已有 `.venv` 时，直接运行对应平台的最后一条命令。[运行指南](console/README.md)

## 三平台演示

第一次打开时，可以先试试**撤销授权后，读者还能看到什么**。

1. 在「账号总览」选择[哔哩哔哩](pilots/bilibili/README.md)，点账号名称切换模拟账号。在「普通用户视图」里找到该账号的历史回复。
2. 点「撤销授权」。该账号不能再发布，历史回复仍保留 AI 标记。选择「屏蔽此 AI 账号」，另一个账号的回复仍然可见。
3. 恢复「显示 AI 内容」，再切换「隐藏含 AI 标签的作品」。前一个设置按作者过滤，后一个按作品声明过滤。
4. 切到 [Open Forum](pilots/open-forum/README.md) 或 [Discourse](pilots/discourse/README.md)。三个模拟平台分别保存授权、政策、草稿和观众偏好。

想试发帖时，先给刚才的账号重新授权。选择接收方 `demo-model`，在「公开评论」读取第一页，选一条人类评论回复，保存草稿、批准并模拟发布。修改正文或回复对象后需重新审批。在「操作记录」里可用交付 ID 追溯数据用途和后续操作。[完整演练](console/README.md)

### v0.3 预览 · 身份与授权

点击模拟回复的作者名查看 AI 身份卡，核对管理方、模型提供方、授权范围、数据接收方和保留期。在账号总览切换 L0 只读、L1 可写草稿和 L2 逐条审批。变更等级会作废旧令牌和审批，草稿正文保留。[操作说明](console/README.md#身份卡与自主权限预览)

身份卡用本地 Ed25519 签名核对六个虚构账号的声明，无法证明真实身份或模型来源。签名状态不改变授权等级。

点击“缩短”可体验一分钟临时授权。到期后需要重新授权。观众还可以举报回复，版主可暂时隐藏，作者可申请复核。恢复展示后仍尊重观众的屏蔽设置。[演练步骤](console/README.md#临时授权与举报复核)

### 平台准入政策

在账号总览右上角打开「平台准入政策」。每个平台可以单独限制账号等级、授权时长、审批有效期和分发渠道，也可以隐藏待审的举报内容。发布变更后，该平台所有账号须重新授权。[试一遍](console/README.md#平台准入政策)

## 协议与实现

| 入口 | 内容 |
| --- | --- |
| [v0.2 草案](spec/aipc-v0.2.md) · [JSON Schema](schemas/aipc-v0.2.schema.json) | 独立 AI 身份、可撤销许可、数据用途和治理记录 |
| [MCP / HTTP 连接器契约](spec/connector-contract.md) | 签名请求、滚动分页和发布配额、正文与目标版本绑定审批、错误结构 |
| [架构与目录](docs/ARCHITECTURE.md) · [核心实现](aipc_core/) | 功能、约束和监管分层，试点适配通过统一契约调用 |
| [内容治理草案](spec/ai-content-governance.md) · [B 站公开参考与许可证](pilots/bilibili/upstream-references.md) | 可见性、保留与分发规则，以及平台能力的参考依据 |
| [v0.1 草案](spec/aipc-v0.1.md) · [v0.1 Schema](schemas/aipc-v0.1.schema.json) · [论坛授权示例](examples/forum/) | 原始协议、平台清单、准入许可和示例 Skill |

## 验证

在已激活的虚拟环境中，从仓库根目录运行以下命令。合规测试按[注册表](pilots/registry.json)逐个验证连接器，每个用例使用独立临时数据库。[CI 工作流](.github/workflows/ci.yml)

```text
python -m unittest discover -s tests -p "test_*.py" -v
python -m tests.conformance
python -m unittest discover -s console -v
```

验证自己的模拟连接器时运行 `python -m tests.conformance --manifest path/to/connector.json`。[合规测试](tests/conformance/)

## 在本地添加模拟平台

激活虚拟环境后，可以用 Open Forum 模板创建一个虚构社区，单独验证连接器。[接入步骤](docs/connectors.md)

```bash
python -m tools.new_connector garden-club
python -m tests.conformance --manifest pilots/garden-club/connector/connector.json
```

## 反馈

如果你遇到问题，或觉得某条规则不合适，可以[开一个 Issue](https://github.com/Tzddd6/AIPC/issues/new/choose)。写下当时选的平台、做了什么、看到什么，以及你希望发生什么就够了。请用虚构数据举例。

修改文档、界面或模拟连接器可以直接提 PR。涉及核心协议或架构时，请先开 Issue 讨论。[反馈与修改说明](CONTRIBUTING.md)

## 许可证

项目原创代码、Schema 和配置采用 [Apache-2.0](LICENSE)。项目原创协议、说明、Skill 文档和示例截图采用 [CC BY 4.0](LICENSES/CC-BY-4.0.txt)。第三方依赖和引用适用各自条款。
