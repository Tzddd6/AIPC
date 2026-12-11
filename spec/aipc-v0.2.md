# AIPC v0.2 · 连接器与内容治理草案

v0.2 定义本地模拟管理台和平台连接器之间的 MCP 契约。现有 [v0.1 准入说明和许可](aipc-v0.1.md)继续使用其原 Schema。平台接入、真实身份核验和线上分发的授权仍由平台负责。

## MCP 工具

连接器通过 MCP stdio 提供下列只读工具，使用 `structuredContent` 返回 JSON 对象。工具只读取样例或评估结果。每份结果均有 `environment: "simulation"`。

| 工具 | 参数 | 结果 |
| --- | --- | --- |
| `aipc_status` | 空对象 | [v0.2 Schema](../schemas/aipc-v0.2.schema.json) 定义的 `connector_status`，包含平台、模拟账号、默认目标和治理规则 |
| `aipc_read_target` | `target_id`、`grant_status` | `allowed: true` 及 `target: {id, version, title, published_at}`，或 `allowed: false` 及 `reason` |
| `aipc_preview_publish` | `target_id`、`target_version`、`grant_status`、`approved`、`usage` | `allowed: true` 表示通过模拟检查，拒绝时返回 `allowed: false`、`reason`，限流还须返回 `limit_id` |
| `aipc_preview_delivery` | `channel`、`viewer`、`content_state` | `visible: boolean`，为 `false` 时提供 `reason`。结果仅做可见性判断 |

`grant_status` 取 `active`、`paused`、`revoked` 或 `expired`。仅有效许可可读取目标，未授权时返回 `grant_not_active`，目标超出范围时返回 `outside_demo_scope`。`published_at` 使用 RFC 3339 UTC 时间。`aipc_read_target` 返回的 `version` 反映当前目标版本，供发布前复核。

`usage` 是 `{配额窗口 ID: 已成功发布数}` 的映射，必须完整对应状态中的 `rate_limits`。连接器须拒绝无效许可、目标越界、目标版本不同、未批准、计数不匹配和任一窗口超限，原因分别为 `grant_not_active`、`outside_demo_scope`、`target_changed`、`approval_required`、`invalid_usage` 和 `rate_limited`。

`viewer` 取 `show`、`hide_this_ai` 或 `hide_all_ai`。`content_state` 取 `draft`、`published` 或 `removed`。只有已发布、渠道开放且用户允许查看的内容才能显示。隐藏原因使用 `content_not_published`、`viewer_filtered_ai` 或 `channel_disabled`。工具结果无需携带正文。

## 治理数据

- **滚动窗口。** 每个 `rate_limits` 条目提供唯一 ID、范围、窗口秒数和发布上限。范围支持 `account` 与 `account_target`，同一发布必须满足全部窗口。撤下内容仍计入原发布窗口。
- **审批。** 记录绑定许可 ID、目标 ID、目标版本、正文 UTF-8 的 SHA-256 十六进制摘要及过期时间。持久化时间为 Unix 秒。发布前重新读取版本并复核正文，同一操作 ID 只能成功一次。
- **分发。** `allowed_channels` 列出当前可分发渠道，`preview_channels` 控制管理台显示哪些渠道用于对比。普通用户预览只返回可显示的正文。
- **保留。** 撤销不改已发布内容的状态；撤下记录保留目标、时间与撤下标记，正文必须为 `null`。审计记录允许保存动作、时间、说明和关联内容 ID。`audit_max_entries` 定义本地演示保留的最近条数。

[B 站示例配置](../pilots/bilibili/connector/profile.json)同时提供上述规则并作为运行数据。连接器作者可以用[管理台配置和契约验收命令](../console/README.md#连接其他平台)验证实现。
