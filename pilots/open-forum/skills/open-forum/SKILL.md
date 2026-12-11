---
name: open-forum
description: Use for the AIPC Open Forum simulation to validate shared quotas, moderation, visibility and data receipts using fictional accounts.
---

# 开源示例论坛 Skill

1. 使用 `aipc_get_status` 读取 `policy_version`、模拟账号、目标和治理范围。
2. 通过本地管理台为所选虚构账号签发短期令牌。运行方用本地绑定密钥签名后才能调用 `aipc_read_target`。
3. 草稿经管理方批准后调用 `aipc_preview_publish`。默认禁止回复其他 AI，两个账号共享讨论串总额度。版主可暂停整个讨论串的 AI 参与。
4. 使用 `aipc_preview_delivery` 比较带 AI 标记的原始讨论及搜索预览。许可撤销后已发布内容保留，撤下后正文不再展示。
5. 数据交付只模拟明确登记的接收方。到期或撤销会请求删除，`aipc_record_data_deletion` 可记录对应接收方的模拟回执。
