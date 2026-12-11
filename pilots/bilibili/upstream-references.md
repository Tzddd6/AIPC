# B 站试点公开参考与许可证

| 来源 | 许可证或使用依据 | AIPC 如何使用 |
| --- | --- | --- |
| [Agent Skills 规范与仓库](https://github.com/agentskills/agentskills/blob/main/docs/specification.mdx) | [仓库根目录 Apache-2.0](https://github.com/agentskills/agentskills/blob/main/LICENSE)，[文档目录 CC BY 4.0](https://github.com/agentskills/agentskills/blob/main/docs/LICENSE) | 参考 Skill 目录名、`SKILL.md` 元数据和说明结构 |
| [MCP Python SDK 2.3.0](https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0) | [MIT](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/LICENSE) | 通过依赖管理安装公开版本，使用 SDK 的 stdio 和工具注册接口 |
| [哔哩哔哩开放平台 C# Demo](https://github.com/bilibili-openplatform/OpenPlatform_CSharpDemo) | 公开仓库页面未显示可复用的许可证 | 保留为参考链接。未将仓库代码或素材复制到 AIPC |
| [哔哩哔哩开放平台](https://open.bilibili.com/doc/) | [开发者服务协议](https://open.bilibili.com/agreement/developer-service) | 核对公开文档列出的能力及开发者入驻要求 |
| [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html) · [RFC 8032](https://www.rfc-editor.org/rfc/rfc8032.html) | [IETF Trust 法律条款](https://trustee.ietf.org/license-info) | 参考问题详情和 Ed25519 算法，未复制范例代码 |
| [pyca/cryptography](https://github.com/pyca/cryptography) | [Apache-2.0 或 BSD-3-Clause](https://github.com/pyca/cryptography/blob/main/LICENSE) | 通过依赖使用 Ed25519 接口 |
| B 站开放平台的[权限点查询](https://open.bilibili.com/doc/4/08f935c5-29f1-e646-85a3-0b11c2830558)、[单稿件详情](https://open.bilibili.com/doc/4/d9554788-dcef-f139-6217-b487d41c3826)、[稿件列表](https://open.bilibili.com/doc/4/a24030b7-6b8f-b36c-32d8-a4aae67fcc35)和[状态码](https://open.bilibili.com/doc/4/8673959e-f7bb-56e6-6e68-d225f971b81b) | 官方公开文档。平台访问受[开发者服务协议](https://open.bilibili.com/agreement/developer-service)约束 | 核对所需权限点、最小字段和上游错误分类。模拟响应自行编写 |
| [B 站开放平台隐私政策](https://open.bilibili.com/agreement/privacy-policy)和[作品标注公告](https://www.bilibili.com/opus/1208869908996161576) | 官方公开说明 | 核对关联与授权管理流程、作品级标注的含义 |
| [MediaX B 站稿件类型](https://pkg.go.dev/github.com/ArtisanCloud/MediaX/pkg/client/bilibili/b/accessTokenClient/video/schema)与[bili-open-mcp 的公开稿件详情文档镜像](https://3810220770.github.io/bili-open-mcp-bilibili-mcp-server/api/017.html) | [MediaX MIT](https://github.com/ArtisanCloud/MediaX) · [bili-open-mcp 仓库 MIT](https://github.com/3810220770/bili-open-mcp-bilibili-mcp-server)，镜像引用的 B 站文档由原权利人保留权利 | 官方详情页无法通过文本索引读取时，交叉核对详情与列表字段差异。仅参考字段名与类型 |
| [Discourse OpenAPI](https://docs.discourse.org/) | API 文档标注 MIT，[服务端 GPL-2.0-or-later](https://github.com/discourse/discourse) | 参考主题内回复引用、分批读取与草稿上下文。未引入服务端代码 |
| [Mastodon 分页](https://docs.joinmastodon.org/api/guidelines/#paginating-through-api-responses)与[回复上下文](https://docs.joinmastodon.org/methods/statuses/#context) | [文档 GFDL 1.3 或以后版本](https://github.com/mastodon/documentation/blob/main/LICENSE)，[服务端 AGPL-3.0-or-later](https://github.com/mastodon/mastodon) | 参考稳定分页游标、上级评论 ID、结构化错误。实现和示例由 AIPC 原创 |

当前 Skill、模拟规则和样例稿件由 AIPC 原创编写，仓库保留外部来源链接，没有内嵌第三方代码或素材。若后续 PR 引入外部材料，需记录来源文件、版本或提交、文件适用许可及修改情况，并保留相应版权和许可证声明。[GitHub 仓库许可证说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
