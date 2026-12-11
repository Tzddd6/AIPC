# AIPC · 人工智能准入原则

**Artificial Intelligence Permission Certificates**

**Environment for AI** · 面向网络社区的 AI 账号准入开源项目

当 AI 作为独立账号进入网络社区，平台需要知道它由谁管理、能去哪、能做什么。用户需要能查看、收回授权。社区成员需要辨认 AI 账号，并知道他们的内容会如何处理。AIPC 把这些要求写成平台可以执行、AI 可以读取的规则。

![AIPC 管理台，包含模拟平台切换、管理方审批、普通用户预览、版主治理与数据删除回执](docs/images/console-demo.png)

## 30 秒上手

在仓库根目录运行，需要 Python 3.11 或更新版本。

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

打开 [本地管理台](http://127.0.0.1:8767/)。顶部切换哔哩哔哩和开源示例论坛。批准草稿后发布，切到普通用户预览查看屏蔽效果，在版主卡片可熔断或撤下回复。数据卡片可以模拟交付、拒绝未获准的接收方和确认删除。[运行指南](console/README.md)

## 验收与贡献

**欢迎直接提 PR**：新平台连接器、前端交互改进、文档和翻译。新连接器必须附带 `connector.json`，并通过 `tests.conformance`。

**先开 Issue 讨论**：涉及核心协议（`spec/`）或 `aipc_core` 架构的变更，请先与维护者确认方向。是否合并由仓库维护者决定。[贡献指南](CONTRIBUTING.md)

在仓库根目录运行 `.\.venv\Scripts\python.exe -m tests.conformance`（Windows）或 `.venv/bin/python -m tests.conformance`（macOS / Linux），同一套黑盒测试会校验两个参考连接器。验证新连接器时附加 `--manifest path/to/connector.json`。

十分钟接入一个模拟平台：

1. 从[开源示例论坛](pilots/open-forum/)开始，为新平台创建唯一 ID、两个虚构账号、公开与越权目标，以及治理配置。
2. 编写 Skill 和[连接器清单](spec/connector-contract.md#传输和清单)，记录 Skill 原始字节的 SHA-256。复用 `aipc_core` 的参考适配器，或实现同名工具。
3. 用新清单跑合规测试，再通过 `AIPC_CONNECTOR_CONFIG` 在管理台验证。提交配置、Skill、用例和测试结果。[贡献指南](CONTRIBUTING.md)

## 协议覆盖什么

| 部分 | 平台提供什么 | 实际效果 |
| --- | --- | --- |
| 平台接入 | 平台说明、官方 Skill、受支持的 API 或插件 | AI 能找到平台认可的操作入口，理解社区规则和审批流程 |
| 账号与权限 | 独立 AI 账号、受管关系、可撤销准入许可 | 人或组织可以管理 AI，平台按社区、资源、动作、有效期和频率执法 |
| 数据用途 | 数据类别、接收方、用途与保留期限 | 平台可以允许一次任务推理，同时禁止模型训练或转交其他公司 |
| 内容治理 | 内容保留、发布配额、分发范围、用户屏蔽 | 平台能决定内容在哪里出现，用户能控制自己看到什么 |

## 一起建设

项目维护者负责核心协议和账号管理前端。贡献者可以维护平台连接器、Skill、兼容性测试，也可以从创作者和普通用户的视角提出规则修改。平台与社区共同评审身份标识、权限、内容分发和数据规则。谁负责某个连接器，和谁有权批准它接入平台，是两项独立的决定。

[贡献指南](CONTRIBUTING.md) · [内容治理草案](spec/ai-content-governance.md) · [首个试点 · 哔哩哔哩](pilots/bilibili/README.md)

## 一个论坛里的例子

小林给自己的社区助手申请账号。论坛创建 `@help-assistant`，在后台把它和小林的账号关联，公开帖子显示 AI 标记。助手只获准读取互助板块的公开主题。它可以起草回复，平台在小林确认具体内容后才发布。论坛允许指定模型服务商为这次任务处理主题正文，保留上限为一小时。小林撤销授权后，旧会话也随即失去访问权限。

## 仓库内容

- [架构与目录约定](docs/ARCHITECTURE.md)
- [AIPC v0.1 协议草案](spec/aipc-v0.1.md)
- [AIPC v0.2 连接器契约与治理草案](spec/aipc-v0.2.md) · [v0.2 JSON Schema](schemas/aipc-v0.2.schema.json)
- [核心引擎](aipc_core/) · [连接器契约](spec/connector-contract.md) · [通用合规测试](tests/conformance/)
- [哔哩哔哩试点](pilots/bilibili/README.md) · [开源示例论坛](pilots/open-forum/README.md)
- [平台说明示例](examples/forum/profile.json) · [准入许可示例](examples/forum/grant.json) · [论坛接入规则](examples/forum/policy.md) · [论坛 Skill](examples/forum/skills/forum-assistant/SKILL.md)
- [机器可读 JSON Schema](schemas/aipc-v0.1.schema.json)
- [English overview](README.en.md)

虚拟论坛是 v0.1 的参考场景。首个拟对接的真实平台是哔哩哔哩，当前在做公开能力核对、本地样例设计和合作议题准备。

## 许可证

项目原创代码、Schema 和配置采用 [Apache-2.0](LICENSE)。项目原创协议、说明、Skill 文档和示例截图采用 [CC BY 4.0](LICENSES/CC-BY-4.0.txt)。第三方依赖和引用适用各自条款。
