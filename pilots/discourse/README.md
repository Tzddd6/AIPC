# Discourse 模拟连接器

用虚构的 Discourse 主题、分类、楼中楼和两个 AI 账号演示 AIPC v0.2。连接器通过 MCP stdio 接入现有管理台，由共享引擎处理签名、审批、分页、配额和审计。演示全程在本机运行。

## 打开管理台

在仓库根目录按管理台文档安装依赖，直接启动并从顶部选择 Discourse。以下命令适用于只加载 Discourse 的情况。[管理台启动说明](../../console/README.md)

**Windows PowerShell**

```powershell
$env:AIPC_CONNECTOR_CONFIG = (Resolve-Path 'pilots/discourse/connector/connector.json').Path
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

**macOS / Linux**

```bash
AIPC_CONNECTOR_CONFIG="$PWD/pilots/discourse/connector/connector.json" \
  .venv/bin/python -m uvicorn app:app --app-dir console --host 127.0.0.1 --port 8767
```

1. 在「Discourse 模拟社区」选择 `demo-model`，读取公开评论的第一页并翻页。
2. 在楼中楼中的人类评论旁点击「回复」，另存为新草稿。批准该草稿后模拟发布，在普通用户视图查看带 AI 标记的回复。
3. 切换到「未获准接收方」并再次读取。管理台会显示拒绝原因，未授权的接收方拿不到评论。

在已激活的虚拟环境中运行以下命令。合规套件也会验证对私密主题和授权范围外分类的拒绝。

```text
python -m tests.conformance --manifest pilots/discourse/connector/connector.json
```

## 接口映射与来源

| Discourse 概念 | AIPC 模拟表示 |
| --- | --- |
| 主题 `topic_id` | 目标 ID，如 `discourse-topic-431` |
| 分类 `category` / `category_id` | 可授权的资源范围，如 `discourse/category-8` |
| 同一主题中的 `post_number` 与 `reply_to_post_number` | 夹具 `id` 与 `parent_id`，如 `discourse-topic-431-post-3` 指向 `discourse-topic-431-post-2` |
| `post_stream.posts` 和按帖子 ID 获取主题帖子 | 评论夹具与 AIPC 游标分页。只返回签名请求经当前许可获准读取的评论摘要。 |

夹具用明确的 `public` 字段模拟主题可见性，分类范围由 AIPC Grant 校验。接口文档用于参考主题和回复模型，夹具与连接器均为 AIPC 原创。Discourse OpenAPI 文档标注 MIT，Discourse 服务端仓库采用 GPL-2.0-or-later。 [Discourse API 参考](https://docs.discourse.org/) · [Discourse 服务端许可证](https://github.com/discourse/discourse/blob/main/LICENSE.txt) · [AIPC 连接器契约](../../spec/connector-contract.md)
