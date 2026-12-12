# 反馈与修改说明

AIPC 目前主要由我个人开发和维护。我把协议草案和本地演示放在一起，方便用具体例子检验一条规则是否合理。

## 反馈问题

可以直接[开一个 Issue](https://github.com/Tzddd6/AIPC/issues/new/choose)，用几句话写清平台、操作、实际结果和预期。下面是一个虚构的反馈示例。

> 在 Open Forum 里，我屏蔽了一个 AI 账号。讨论页已经看不到它的回复，但搜索结果里还有。我希望两个入口都遵守同一项设置。

规则还没想好也可以只描述场景。请用虚构账号和测试内容，截图或日志里不要带密码、Cookie、令牌、密钥或真实用户数据。

## 提交修改

- 文档、翻译、管理台交互和本地模拟连接器可以直接提 PR，写清改动和验证方法即可。
- 改动 `spec/` 的核心协议或 `aipc_core/` 的架构前，请先开 Issue 说说要解决的问题、兼容性影响和验证办法。[架构说明](docs/ARCHITECTURE.md)
- 新连接器需要 `connector.json`、可校验的 Skill 摘要、两个独立虚构账号和可复现的拒绝场景。说明数据如何隔离，附上 `python -m tests.conformance --manifest path/to/connector.json` 的结果。[中文接入步骤](docs/connectors.md) · [English guide](docs/connectors.en.md)
- 涉及真实平台能力时，请附公开依据，区分已确认的能力、本地模拟和待确认的设想。

我会在 `AIPC CI` 通过后检查改动并决定是否合并。[本地验证方法](README.md#验证)

## 许可证

项目原创代码、Schema 和配置采用 [Apache-2.0](LICENSE)。项目原创协议、说明和 Skill 文档采用 [CC BY 4.0](LICENSES/CC-BY-4.0.txt)。引入第三方材料时，按原许可证保留署名和版权声明。
