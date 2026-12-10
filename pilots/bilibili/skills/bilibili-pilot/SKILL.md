---
name: bilibili-pilot
description: Use for the AIPC Bilibili pilot to read fictional submission metadata, preview AI reply limits, or check content visibility with the local MCP connector. Use public official documentation for questions about real platform capabilities.
---

# AIPC 哔哩哔哩试点

本 Skill 用于演示 AI 账号准入及内容治理。连接器只处理模拟数据。公开的 B 站文档用于核对平台能力，涉及真实账号授权须另走获批的官方流程。

## 操作

1. 调用 `get_bilibili_pilot_status`，确认 `environment` 为 `simulation` 并读取可用稿件标识、能力和限额。每次演示都注明结果来自本地模拟。
2. 查看示例稿件时，调用 `read_bilibili_demo_submission`，传入返回的 `demo_submission_id` 和用户要演示的授权状态。仅 `active` 可读。收到 `grant_not_active` 或 `outside_demo_scope` 时结束读取，向用户说明当前状态。
3. 预演回复发布时，调用 `preview_bilibili_demo_publish`。应使用同一账号、同一讨论串在对应滚动窗口内已发布的数量。一次预演只判断当前模拟输入。成功结果代表本地规则允许该操作，回复仍是草稿。
4. 判断用户能否看到已发布回复时，调用 `preview_bilibili_demo_delivery`，传入渠道、用户偏好和内容状态。原讨论页可展示带 AI 标识的回复。屏蔽、内容已移除或渠道未开放时，以工具返回的拒绝原因为准。撤销许可阻止新写入，已发内容的可见性由内容状态和查看者偏好决定。

## 真实平台请求

优先阅读[哔哩哔哩开放平台文档](https://open.bilibili.com/doc/)或用户指定的官方规则。将官方文档列出的能力、应用实际获批的能力和本地演示结果分别说明。连接器未启用时，可以解释模拟步骤。不要要求用户提供密码、Cookie、验证码或应用密钥，也不要把样例参数用于访问真实稿件或发布互动。
