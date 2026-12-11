# AIPC v0.2 连接器契约

参考连接器运行在本地模拟环境，使用同一个 SQLite 文件与平台命名空间共享状态。平台身份、目标和配额规则由连接器配置提供。平台级数据库不跨平台共享额度。

## 传输和清单

- MCP stdio 工具顶层参数为 `request`。HTTP 等价接口为 `POST /aipc/{tool}`，正文是同一个 `request` 对象，监听回环地址。
- 请求对象包含 `arguments`，受保护工具另有 `authorization`。成功结果包含 `environment: "simulation"`。MCP 错误在 `structuredContent.problem` 返回，HTTP 直接返回 `application/problem+json` 和对应状态、头部。
- [Schema](../schemas/aipc-v0.2.schema.json)定义清单 `connector_manifest`。清单包含 `platform_id`、`transport` 和 `skill.path`、`skill.sha256`。stdio 追加 `args` 并可自选可执行 `command`，HTTP 指定本机 `url`。相对路径以清单目录为基准。发起连接前验证 Skill 原始字节和远端平台 ID。
- HTTP 模拟适配器用 `X-AIPC-Test-Scope: conformance-<32 位十六进制>` 为合规测试隔离状态；同一测试的两个客户端用相同值。`DELETE /aipc/test-scope` 带同一头部时释放该命名空间，缺少测试头部时拒绝操作。普通请求使用默认状态。

## 工具

| 工具 | `arguments` | 主要结果与约束 |
| --- | --- | --- |
| `aipc_get_status` | `{}` | `connector_status`，包括 `policy_version`、账号、能力、目标、配额、分发和获批数据用途 |
| `aipc_read_target` | `target_id`, `data_category`, `recipient`, `purpose` | 有效许可和签名、公开且在授权板块、用途和接收方精确匹配时，返回最少目标字段和 `delivery` 记录 |
| `aipc_preview_publish` | `target_id`, `target_version`, `body`, `operation_id`, 可选 `parent_id` | 复核许可、社区准入、审批、防 AI 回复 AI 和共享配额，返回 `allowed`，不占用发布额度 |
| `aipc_publish` | 同预演 | 在一个事务中校验、写入回复及消费审批。已成功操作可用同样参数重放并得到同一 `post_id` |
| `aipc_preview_delivery` | `channel`，可选 `target_id` | 根据渠道、内容状态和模拟观众偏好返回 `visible`, `reason`, `posts`。隐藏内容不返回正文 |
| `aipc_record_data_deletion` | `delivery_id`, `recipient` | 验证已有删除请求与接收方，重复调用得到相同模拟 `deletion_receipt` |
| `aipc_issue_token` | `account_id`, `grant_id`, `public_key`, 可选 `ttl` | 在模拟管理员边界内签发不超过 300 秒、不晚于许可期限的单平台令牌 |
| `aipc_introspect` | `{}` | 实时校验令牌、签名、许可及策略版本后返回有效许可 ID |
| `aipc_snapshot` | 可选 `account_id` | 本地管理演示状态。仅返回模拟令牌指纹与过期时间 |
| `aipc_manage` | `action`, 可选 `account_id` 和操作字段 | 模拟授权、暂停、恢复、撤销、保存草稿、审批、切换准入或 AI 回 AI、屏蔽和撤下 |

受保护工具为读取、预演、发布和内省。`authorization` 包含不透明 `token` 及 `proof: {issued_at, nonce, signature}`。公钥和签名使用十六进制。签名为 Ed25519，覆盖按紧凑 JSON 序列化的 `[平台 ID, 工具名, 令牌 SHA-256, arguments, issued_at, nonce]`。对象键排序，ASCII 转义，不允许非有限数。每次请求使用新 nonce，并校验平台受众、短期时间窗口和重放。此处是本地持有证明，真实平台需要接入正式的 OAuth 2.0 和 DPoP 授权服务。

本地管理函数信任调用本地进程的人，`aipc_manage` 的角色入口用于演示。线上环境须独立验证管理方、社区管理员、观众和数据接收方，才能调用对应操作。删除通知保存在模拟审计和状态中。

合规测试可用 `aipc_manage` 的 `rotate_policy`（`policy_version`）和 `update_target_version`（`target_version`）修改隔离环境的当前版本，验证另一连接器不会继续使用旧许可或审批。

## 错误及测试

错误含 `type`, `title`, `status`, `code`。`invalid_token` 为 401。`admission_denied`、`policy_changed`、`approval_required`、`ai_reply_denied` 为 403。操作 ID 绑定冲突为 `operation_conflict`。`rate_limited` 为 429，含限制 ID 和精确 `retry_at`，HTTP 同时给出向上取整的 `Retry-After`。存储不可用时给出 `authorization_unavailable`。

参考试点通过 `test_targets` 指定其他板块和私密目标，至少提供两个独立 AI 账号和一个可用分发渠道。合规配置应允许一次发布填满共享讨论串窗口，并提供可分别演示撤销触发和两秒内自然到期的接收方。`read_per_minute` 提供读取窗口的上限。[贡献指南](../CONTRIBUTING.md)
