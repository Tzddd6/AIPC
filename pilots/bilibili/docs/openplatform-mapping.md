# B 站开放平台能力映射与缺口清单

本次核对于 2026 年 12 月 11 日完成。试点运行在本地，样例稿件和评论均为虚构数据。资料来源和许可见[公开参考](../upstream-references.md)。

| AIPC 概念 | 可核对的 B 站能力 | 缺口与本地行为 |
| --- | --- | --- |
| Grant 与 Scope | 开放平台提供 OAuth2 账号授权。`USER_INFO` 查询用户已勾选的权限点。`ARC_BASE` 涵盖经授权的稿件基础查询，也有其他用途。仅采用获批的只读能力需要在应用侧单独限制。[开放平台](https://open.bilibili.com/doc/) · [权限点查询](https://open.bilibili.com/doc/4/08f935c5-29f1-e646-85a3-0b11c2830558) | AIPC Grant 另外绑定独立 AI 账号、目标、审批及数据用途，平台权限点本身无法表达这些边界。 |
| 最小化目标字段 | 授权稿件详情和列表可用。详情提供 `resource_id`、`tid`、`ptime` 等字段，标题可由授权列表获得。审核状态无法确定稿件公开性或评论设置。[稿件详情](https://open.bilibili.com/doc/4/d9554788-dcef-f139-6217-b487d41c3826) · [稿件列表](https://open.bilibili.com/doc/4/a24030b7-6b8f-b36c-32d8-a4aae67fcc35) | 裁剪层只保留稿件 ID、标题、分区、发布时间与归一化可见性。官方数据无法确认可见性时保留 `unknown`。四种评论准入状态由本地样例模拟。 |
| AIPC 本地撤销 | AIPC 本地记录中的 Grant、令牌、待发布审批和数据删除流程。 | 本地撤销立即拒绝 AIPC 操作并请求删除已交付样例。 |
| B 站开放平台解除授权 | UP 主可查看并管理平台端授权和关联。[开放平台隐私政策](https://open.bilibili.com/agreement/privacy-policy) · [开发者服务协议](https://open.bilibili.com/agreement/developer-service) | 这是独立的平台事件。未来获批接入后，平台授权失效应阻止继续使用对应能力。本地撤销的回执只确认 AIPC 事件。 |
| 错误码 | 文档列有令牌失效 `127001`、缺少应用权限 `127007`、用户未授权 `127011`、限频 `127009` 和 `127306`。[官方状态码](https://open.bilibili.com/doc/4/8673959e-f7bb-56e6-6e68-d225f971b81b) | 映射为 RFC 9457 结构的 `invalid_token`、`admission_denied` 或 `rate_limited`。未知失败按 `authorization_unavailable` 处理。 |
| 作品级 AI 标签 | B 站投稿的创作声明支持“含有 AI 生成内容”。[作品标注公告](https://www.bilibili.com/opus/1208869908996161576) | 本地使用 `contains_ai_generated_content`。公开稿件接口能否返回该标签仍待确认。 |
| 独立 AI 身份、作者级标记、评论屏蔽 | 在本次核对的公开接口中未确认。 | 等待平台确认独立 AI 账号的分配、作者级 AI 身份与评论区按 AI 账号屏蔽。 |
| 受控评论读取与审批写入 | 在本次核对的公开授权稿件资料中未确认面向本试点的评论读写授权。 | 评论分页、楼中楼、审批发布和三级熔断均在本地模拟。待平台明确独立权限与审核接口。 |
