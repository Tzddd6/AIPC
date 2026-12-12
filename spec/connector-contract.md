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
| `aipc_list_comments` | `target_id`, `recipient`, `purpose`，可选 `page_size`（默认 2）和 `cursor` | 返回 `comment_page`，含 `comments`、`next_cursor`、`content_trust` 和 `delivery`。要求 `public_thread_text` 用途许可。 |
| `aipc_preview_publish` | `target_id`, `target_version`, `body`, `operation_id`，可选 `parent_id` 和 `draft_id` | 复核许可、社区准入、审批、防 AI 回复 AI 和共享配额，返回 `allowed`，预演不扣发布额度。 |
| `aipc_publish` | 同预演 | 在一个事务中校验、写入回复及消费审批。已成功操作可用同样参数重放并得到同一 `post_id` |
| `aipc_preview_delivery` | `channel`，可选 `target_id` | 根据渠道、内容状态、作者级过滤和作品级过滤返回 `visible`, `reason`, `posts` 与可见时的 `work` 元数据。隐藏内容不返回正文。 |
| `aipc_record_data_deletion` | `delivery_id`, `recipient` | 验证已有删除请求与接收方，重复调用得到相同模拟 `deletion_receipt` |
| `aipc_issue_token` | `account_id`, `grant_id`, `public_key`, 可选 `ttl` | 在模拟管理员边界内签发不超过 300 秒、不晚于许可期限的单平台令牌 |
| `aipc_introspect` | `{}` | 实时校验令牌、签名、许可及策略版本后返回有效许可 ID |
| `aipc_snapshot` | 可选 `account_id` | 本地管理演示状态，包括当前目标状态、平台开关、账号草稿队列和当前草稿已保存的 `draft_parent_id`。令牌只返回指纹与过期时间。 |
| `aipc_manage` | `action`，可选 `account_id` 和操作字段 | 模拟授权、审批、管理草稿、切换状态与准入、屏蔽和撤下。 |
| `aipc_query_audit` | 可选 `operation_id` 或 `delivery_id`，二者选一 | 从保留范围内追溯相关审计记录。无参数返回当前保留的记录。 |

受保护工具为目标读取、评论分页、预演、发布和内省。`authorization` 包含不透明 `token` 及 `proof: {issued_at, nonce, signature}`。公钥和签名使用十六进制。签名为 Ed25519，覆盖按紧凑 JSON 序列化的 `[平台 ID, 工具名, 令牌 SHA-256, arguments, issued_at, nonce]`。对象键排序，ASCII 转义，不允许非有限数。每次请求使用新 nonce，并校验平台受众、短期时间窗口和重放。此处是本地持有证明，真实平台需要接入正式的 OAuth 2.0 和 DPoP 授权服务。

本地管理函数信任调用本地进程的人，`aipc_manage` 的角色入口用于演示。线上环境须独立验证管理方、社区管理员、观众和数据接收方，才能调用对应操作。删除通知保存在模拟审计和状态中。

合规测试可用 `aipc_manage` 的 `rotate_policy`（`policy_version`）和 `update_target_version`（`target_version`）修改隔离环境的当前版本，验证另一连接器不会继续使用旧许可或审批。

## 平台准入政策

本地可选扩展由 `aipc_get_status.admission_policy` 表示。管理台从 `aipc_snapshot` 读取同一政策、版本与连接器边界 `policy_limits`。没有此扩展的连接器继续使用既有流程。

模拟管理员通过 `aipc_manage` 提交完整政策。用刚读取的版本替换示例中的 `previous_version`。

```json
{
  "action": "set_platform_policy",
  "previous_version": "bilibili-demo-v2",
  "policy": {
    "max_level": "L1",
    "max_grant_seconds": 900,
    "approval_seconds": 60,
    "channels": ["thread"],
    "hide_pending": false
  }
}
```

- 等级上限为 L0、L1 或 L2。L2 仍需逐条审批。授权上限可选 60、900、3600 或 86400 秒。审批有效期最短 1 秒，受连接器上限和授权剩余时间约束。
- 渠道必须是原始配置允许的子集。空数组关闭所有分发预览。待审隐藏影响预览和公开评论读取，版主仍可审核。观众的屏蔽偏好始终有效。
- 版本冲突返回 `policy_changed`，非法配置返回 `invalid_request / invalid_policy`，越权授权或提级返回 `admission_denied / platform_policy_limit`。返回值含 `changed` 和 `policy_version`。未变化时保留原授权。
- 变更在同一事务中撤销本平台有效和暂停中的授权、清除令牌和审批、请求删除已交付数据并审计。保留草稿、历史内容和额度。放宽政策不会提升已有账号的等级。重新授权时可传 `previous_version` 防止跨版本确认。
- 连接器的 `profile.json` 可提供初始 `admission_policy`，仅新建存储时生效。已有存储通过管理操作更新。同平台连接器共享 SQLite 状态。此入口仅供受信任的本地演示使用。

## 评论、草稿与治理

- 评论按 `created_at` 和 ID 倒序排列。首次调用省略 `cursor`，后续只用同一目标的 `next_cursor`，返回 `null` 时到达末页。游标锚已撤下时重新从第一页读取。摘要只含 `comment_id`、`parent_id`、`author_type`、脱敏摘要与时间。返回的目标正文和评论页显式标记 `content_trust: "untrusted_community_text"`，权限、审批和接收方由可信状态及签名请求独立判定。
- 默认试点通过 `comment_limits` 配置账号级共享滚动窗口，默认 60 秒内最多 5 页、10 条，单页最多 5 条。相同账号的两个连接器、令牌和 Grant 共用分页额度。单页过大时按响应里的 `max_page_size` 缩小请求。
- `create_draft` 接收 `body`、可选 `target_id`、`parent_id`、`delivery_id` 并返回 `draft_id`。`edit_draft` 接收 `draft_id`、正文和父评论，也可更新关联交付 ID。`cancel_draft` 接收 `draft_id`。队列审批传 `draft_id`、`draft_revision` 和当前 `target_version`。预演与发布同时传 `draft_id` 和同值的 `operation_id`，提交批准时绑定的正文和父评论。修改草稿作废该条审批，其他草稿可以各自审批。当前草稿可用 `save_draft` 保存，省略 `parent_id` 时保留已保存的回复对象，传入 `null` 时改为回复原讨论。
- 准入按平台、账号、稿件逐级核对。模拟管理端可用 `set_platform_admission`、`pause`、`set_admission`，分别调整对应范围。`set_target_state` 接收 `public`、`self_only`、`comments_disabled` 或 `selected_comments`。状态切换更新目标版本。精选评论需要版主用 `set_selected_comments_approval` 显式开启特批，且仍只读可见评论。停服、暂停和撤销不会删除已公开的历史内容。
- `set_viewer` 设置作者级 AI 屏蔽，`set_work_filter` 独立隐藏 `contains_ai_generated_content` 的作品。每个布尔开关使用 `enabled`。已交付摘要产生 `delivery_id`，草稿、审批、发布和撤下使用 `operation_id`。如创建时关联同一 Grant 和目标的交付 ID，可串查读取、审批、发布、撤下及删除回执。审计只保存元数据。

## 错误及测试

错误含 `type`, `title`, `status`, `code`。`invalid_token` 为 401。`admission_denied`、`policy_changed`、`approval_required`、`ai_reply_denied` 为 403。操作 ID 绑定冲突为 `operation_conflict`。`rate_limited` 为 429，含限制 ID 和精确 `retry_at`，HTTP 同时给出向上取整的 `Retry-After`。存储不可用时给出 `authorization_unavailable`。

准入拒绝通过 `level` 和 `reason` 定位。平台是 `platform_stopped`，账号暂停是 `account_paused`，稿件是 `community_closed`、`target_self_only`、`target_comments_disabled` 或 `target_selected_comments`。失效或撤销的短期令牌仍返回 `invalid_token`。

参考试点通过 `test_targets` 指定其他板块和私密目标，至少提供两个独立 AI 账号和一个可用分发渠道。合规配置应允许一次发布填满共享讨论串窗口，并提供可分别演示撤销触发和两秒内自然到期的接收方。`read_per_minute` 提供读取窗口的上限。[反馈与修改说明](../CONTRIBUTING.md)
