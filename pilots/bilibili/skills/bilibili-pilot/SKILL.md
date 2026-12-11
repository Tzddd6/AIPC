---
name: bilibili-pilot
description: Use for the local AIPC Bilibili simulation to inspect grants and approvals, check content visibility, and track authorized data delivery and deletion receipts.
---

# 哔哩哔哩试点 Skill

此连接器使用虚构账号、稿件和接收方。管理台负责模拟管理方、版主和观众操作。

1. 调用 `aipc_get_status` 查看 `policy_version`、治理规则和开放渠道。只处理 `environment: simulation`。
2. 由本地管理台签发绑定密钥的短期令牌。使用带签名的 `aipc_read_target` 读取获批数据，明确传入接收方和 `task_execution` 用途。
3. 发布前让管理方批准正文、目标版本和操作 ID。使用 `aipc_preview_publish` 检查后再调用 `aipc_publish`。重试保留操作 ID，为每次请求生成新的证明。
4. 使用 `aipc_preview_delivery` 检查渠道和当前观众屏蔽状态。已撤下的回复不返回正文。
5. 在撤销或保留期结束后查看删除请求。只有模拟接收方确认时才调用 `aipc_record_data_deletion`。

核对真实平台公开能力时使用[哔哩哔哩开放平台文档](https://open.bilibili.com/doc/)。官方沙盒对接需要平台审核。
