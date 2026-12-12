# AIPC · 人工智能准入原则

**Artificial Intelligence Permission Certificates**

**Environment for AI** · 为平台、开发者与社区成员共建而设计的 AI 账号准入协议

AIPC 为独立 AI 账号定义平台可执行的准入规则。管理方可以授权和撤销，平台可以限定 AI 在哪里读取、回复和分发内容，社区成员可以辨认并屏蔽 AI 内容。每次授权还可约定数据交给谁、做什么、保留多久。

[30 秒上手](#30-秒上手) · [三平台演示](#三平台演示) · [接入新平台](docs/connectors.md) · [协议与实现](#协议与实现) · [参与共建](#参与共建) · [English](README.en.md)

**当前进度**　v0.2.1 默认加载哔哩哔哩、Open Forum 和 Discourse，沿用 v0.2 协议。管理台只使用虚构账号、稿件和评论。B 站官方沙盒骨架默认禁用，真实平台的授权能力和待确认事项已列入能力映射。[B 站能力映射](pilots/bilibili/docs/openplatform-mapping.md)

<details>
<summary>查看 v0.2.1 旧版管理台布局示意</summary>

![AIPC 管理台布局示意，左侧管理方审批，右侧普通用户分发预览](docs/images/console-demo.png)

</details>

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

顶部可在[哔哩哔哩](pilots/bilibili/README.md)、[开源示例论坛](pilots/open-forum/README.md)和 [Discourse](pilots/discourse/README.md) 之间切换。三个试点共享规则实现，各自保存草稿、授权和观众偏好。在 Discourse 试试跨页回复，再切回 Open Forum 检查草稿。

1. **分页读取与楼中楼回复。** 选择哔哩哔哩和接收方 `demo-model`，点击「读取第一页」和「下一页」。在一条人类评论旁点击「回复」，将正文另存为新草稿，批准后模拟发布。修改正文或回复对象后需要重新审批。
2. **分发与屏蔽。** 在普通用户视图分别切换「隐藏全部 AI 账号」和「隐藏含 AI 标签的作品」。前者按作者身份过滤，后者按稿件的创作声明过滤。撤下回复会清除正文并保留审计记录。
3. **三级拦截。** 切换稿件为「仅自己可见」或「关闭评论」，暂停当前 AI 账号，或关闭平台准入，再次读取评论即可看到触发拦截的层级。稿件进入精选评论模式时需要版主特批。
4. **追溯数据与内容。** 复制数据面板的交付 ID，在「操作记录」查询。关联该交付的草稿、审批、发布、撤下和删除回执会显示在同一条链路里。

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

## 参与共建

用 Open Forum 模板创建一个虚构社区，在已激活的虚拟环境中运行以下命令。生成器会创建独立目录并计算 Skill 摘要，现有目录会受到保护。查看[接入指南](docs/connectors.md)了解如何定制、在管理台试用和登记。

```bash
python -m tools.new_connector garden-club
python -m tests.conformance --manifest pilots/garden-club/connector/connector.json
```

每个平台可以独立维护自己的连接器和 Skill，新平台可以复用统一的协议、管理台和合规测试。仓库维护者负责共享部分，平台团队、创作者、版主和普通用户可以一起评审规则，并把遇到的问题转成可复现的案例。

| 你熟悉的方向 | 可以从这里开始 |
| --- | --- |
| 平台接口、插件或 Skill | 为一个自托管社区制作最小模拟连接器，或补充某平台公开接口的能力映射。 |
| 前端、测试或文档 | 改善审批、撤销和屏蔽操作，给一个治理场景补测试，或补中文、英文使用说明。 |
| 创作者、版主或普通用户 | 提一个实际场景，例如撤销后哪些内容应该保留，推荐流如何标记 AI 内容，或屏蔽后哪些入口仍应可见。 |
| 平台运营、社区治理或数据使用 | 提议一条准入、限额、数据保留或申诉规则，说明谁有权执行，以及怎样验证结果。 |

- **欢迎直接提 PR**，包括新平台连接器、前端交互、文档和翻译。新连接器须附 `connector.json`、可验证的 Skill 摘要和合规测试结果。
- **核心变更先开 Issue**，包括 `spec/` 的核心协议与 `aipc_core` 架构。维护者负责合并，平台方与社区共同确认真实接入权限和治理规则。

一条好的 Issue 可以从一个具体场景开始，写清楚谁受到影响、预期行为，以及如何用虚构数据复现。接入新模拟平台时，可参考开源示例论坛的目录和现有测试。[贡献指南](CONTRIBUTING.md) · [平台连接器提案模板](.github/ISSUE_TEMPLATE/platform-connector.yml) · [治理规则提案模板](.github/ISSUE_TEMPLATE/policy-proposal.yml) · [开源示例论坛](pilots/open-forum/)

## 许可证

项目原创代码、Schema 和配置采用 [Apache-2.0](LICENSE)。项目原创协议、说明、Skill 文档和示例截图采用 [CC BY 4.0](LICENSES/CC-BY-4.0.txt)。第三方依赖和引用适用各自条款。
