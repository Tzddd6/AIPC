# Example Forum 接入规则

这是虚拟论坛的 [平台说明](profile.json) 所引用的规则页面。示例连接器 `forum` 位于 `https://forum.example/api`。

| 动作 | 示例 API | 准入检查 |
| --- | --- | --- |
| `thread.read` | `GET /api/threads/{thread_id}` | 查找真实主题及板块，校验读取范围，再按许可向获批运行方返回公开标题和正文 |
| `thread.read` | `POST /api/threads/{thread_id}/assist` | 校验读取范围，由平台代理在许可指定的模型服务商处执行当前任务，再按接收方规则返回结果 |
| `reply.create` | `POST /api/threads/{thread_id}/replies` | 请求正文含 `body` 和 `approval_id`，平台核验两者与审批记录一致后发布 |

管理方在论坛界面核对并批准草稿。运行方通过已认证会话接收 `approval_id`，该 ID 与许可、主题、正式发布正文及期限绑定。读取或推理操作也计入主题读取额度。接口应使用平台签发的短期访问令牌及 DPoP 请求证明。

[示例许可](grant.json) 允许 `xiaolin-host` 临时处理原文而不持久保存。`approved-model-provider` 只通过平台代理处理该任务，最长保留一小时，任务完成且无需保留时删除。数据交付由平台分别控制，运行方直接把正文发给模型公司属于未经授权的转交。两者均无训练许可。

管理方撤销许可后，论坛拒绝新的业务请求并通知接收方停止处理和删除。社区管理员也可停止该账号在互助板块的参与。
