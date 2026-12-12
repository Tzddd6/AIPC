# AIPC 架构与目录约定

AIPC 的共享代码按职责分层，平台适配按平台组织。v0.2.1 默认运行三个本地模拟试点，协议版本为 0.2。通用管理台经 MCP 或 HTTP 契约调用连接器，连接器再调用核心引擎。受保护动作由引擎统一校验许可、执行规则并写入共享状态。

## 职责边界

| 职责 | 负责什么 | 当前实现 |
| --- | --- | --- |
| 约束 `constraints/` | 判断请求能否执行。包括身份、许可、审批、范围与限额。 | [auth.py](../aipc_core/constraints/auth.py) 管令牌和签名防重放，[grant.py](../aipc_core/constraints/grant.py) 管许可状态、策略版本、目标范围与 AI 回复 AI 拦截，[approval.py](../aipc_core/constraints/approval.py) 管正文和目标版本审批绑定，[rate_limit.py](../aipc_core/constraints/rate_limit.py) 管读取限额及账号、讨论串共享发布限额和 `retry_at`。 |
| 监管 `governance/` | 管理内容的可见性和数据生命周期。 | [delivery.py](../aipc_core/governance/delivery.py) 管分发渠道、观众屏蔽和历史内容的 AI 标记，[moderation.py](../aipc_core/governance/moderation.py) 管版主熔断和撤下，[data_privacy.py](../aipc_core/governance/data_privacy.py) 管数据用途白名单、保留期和删除回执。审计由 [Engine](../aipc_core/engine.py) 随动作写入。 |
| 功能 `capabilities/` | 编排动作、转换传输格式、管理事务和迁移。执行前使用约束和监管给出的决定。 | [Engine](../aipc_core/engine.py) 编排动作，[adapters.py](../aipc_core/adapters.py) 负责 MCP / HTTP，[store.py](../aipc_core/store.py) 和 [migrate.py](../aipc_core/migrate.py) 负责持久化。[errors.py](../aipc_core/errors.py) 提供共享的 `Problem`，适配器映射到传输层。 |
| 平台 `pilots/<platform>/` | 提供清单、平台字段映射、配置、Skill、测试数据和平台文档。平台特有的取值由配置表达，共同执法逻辑由核心提供。 | [哔哩哔哩](../pilots/bilibili/README.md)、[开源示例论坛](../pilots/open-forum/README.md)和 [Discourse](../pilots/discourse/README.md)。[管理台](../console/README.md)走[统一连接器契约](../spec/connector-contract.md)。 |

[规范 `spec/`](../spec/)定义协议和治理语义，[Schema `schemas/`](../schemas/)定义可校验的字段结构。平台资料给出本平台采用的配额、分发渠道和数据用途，[validation.py](../aipc_core/validation.py)统一核对 Schema、许可子集、同源关系和 Skill 原始字节摘要。

版主开启或关闭 AI 回复 AI 的开关属于监管。发布前读取开关并拦截违规请求属于约束。内容的写入、审批消费和幂等结果由动作编排放在同一 SQLite 事务里完成。现有连接器和管理台仍可经 [旧鉴权入口](../aipc_core/auth.py) 导入签名和令牌工具。

[评论分页](../aipc_core/capabilities/comments.py)和[草稿队列](../aipc_core/capabilities/drafts.py)由三个试点共用。引擎每次从事务中的平台、账号和目标状态重新判定准入，并在成功交付后记录额度。作者级屏蔽和作品级标签接受独立的观众偏好。保留的[审计记录](../aipc_core/governance/audit.py)可按操作或交付 ID 追溯。

B 站连接器通过[本地数据源](../pilots/bilibili/connector/sources.py)启动共享引擎。该模块还提供禁用的官方沙盒骨架，用公开字段结构的本地夹具验证稿件字段裁剪和错误映射。[开放平台能力映射](../pilots/bilibili/docs/openplatform-mapping.md)

```mermaid
flowchart LR
    UI["通用管理台"] --> Contract["MCP / HTTP 契约"]
    Contract --> Platform["平台适配"]
    Platform --> Engine["Engine 动作编排"]
    Engine --> Constraints["约束校验"]
    Engine --> Governance["监管决策"]
    Engine --> Store["SQLite 事务"]
```

[注册表读取器](../aipc_core/registry.py)按[显式列表](../pilots/registry.json)解析默认清单，在启动前校验 ID、重复项和 Skill 摘要。管理台和默认合规套件共用顺序。单独指定清单时只加载指定的连接器。新增试点可用 [Open Forum 模板](connectors.md) 生成。

## 渐进式整理

下列名称用于确定后续改动的落点。实际路径以上面的当前实现为准。

| 未来落点 | 随实际规则或功能改动逐步抽取 |
| --- | --- |
| `spec/protocol/`、`spec/governance/` | 协议、连接器契约归入前者，内容治理、数据留存与审计规范归入后者。 |
| `aipc_core/capabilities/` | 核心动作继续由 `Engine` 编排。跨平台共享的评论和草稿功能已归入该目录。未来可按实际变更整理 MCP / HTTP 和持久化模块。 |
| `platforms/<platform>/` | 平台结构稳定后，可从 `pilots/` 迁入。每个平台可用 `connector.json`、`adapter/`、`skills/` 和 `docs/` 组织专属资料。 |

每次迁移改一个职责单元，延续 `from aipc_core import Engine, Problem` 的公开入口。同步核对管理台和连接器已使用的导入路径、标准工具名、错误码与状态格式。保留受保护动作的校验顺序、发布原子性以及同平台跨连接器共用额度的行为。平台目录移动时，随同更新清单相对路径、Skill 摘要校验、测试配置和文档链接。

约束或监管规则先跑[核心测试](../tests/test_core.py)，传输变更补跑[适配器测试](../tests/test_adapters.py)。结构改动再用[注册平台合规测试](../tests/conformance/)及[管理台端到端测试](../console/test_console.py)检查正常入口。核心协议和架构变更先按[贡献指南](../CONTRIBUTING.md)开 Issue 讨论。
