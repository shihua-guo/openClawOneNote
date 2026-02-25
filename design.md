收到，你的约束我都记下来了：**个人 OneDrive + 只索引你自己的 notebooks + 本地 OpenAI 兼容 embedding（Qwen）+ 第一期开启 OCR + 内网自用 + 需要“手动同步某个页面”接口 + 自动同步可开关（前后端都要）**。

下面给你一套**按路线 A（Microsoft Graph）可直接落地的整体计划**，包含模块拆分、数据流、接口设计、同步/开关、OCR 方案与部署形态。

------

## 总体架构（你要的链路）

**Graph(OneNote) → 清洗/切分 → OCR(图片/PDF) → Embedding(本地 Qwen / OpenAI 兼容) → Qdrant → FastAPI 搜索接口 → 前端搜索 UI**

> Embedding 服务建议用 **vLLM 的 OpenAI 兼容服务器**，它支持 `/v1/embeddings`（前提是你加载的是 embedding 模型）。([vLLM](https://docs.vllm.com.cn/en/latest/serving/openai_compatible_server/?utm_source=chatgpt.com))
> Qwen 侧建议直接用 **Qwen3-Embedding 系列**做向量化（专门为 embedding/rerank 训练），而不是用 Instruct 模型硬凑 embedding。([arXiv](https://arxiv.org/abs/2506.05176?utm_source=chatgpt.com))

------

## 模块拆分（后端）

### 1) `auth`：Graph 认证（一次 Windows 登录即可，Linux 长跑）

- 用 **Device Code Flow**：Linux 端输出 code，你用 Windows 浏览器登录授权一次，后端保存 refresh token（加密存储）。
- 个人 OneDrive 用 `common/consumers` 这类租户即可（实现时用 MSAL 会更稳）。

### 2) `onenote_client`：抓取 OneNote 结构与页面内容

- 列 notebooks / sections / pages（只取你账号下的）。
- 拉页面正文：`/pages/{id}/content` 获取 HTML。
- **按 section 分批拉 pages**，避免一次拉全量容易出问题（OneNote 大库尤其明显）。

### 3) `parser`：HTML → 结构化文本

- 目标：保留标题层级、列表、表格（至少转成可读文本），并把 OneNote 页面拆成 chunk。
- 输出：`DocumentChunk { text, page_id, title, section, notebook, chunk_index, anchors... }`

### 4) `ocr`：图片/PDF OCR（第一期就做）

**你要 OCR，我建议做成“异步队列 + 去重缓存”，避免每次同步都重复烧算力/Token：**

- 从页面 HTML 里提取图片/附件资源 URL（Graph 资源）。
- 下载资源，计算 `sha256`（或 Graph 的 etag/lastModified）作为缓存 key：
  - 已 OCR 过 → 直接复用文本
  - 未 OCR → 进队列跑 OCR → 回写结果
- OCR 输出并入 chunk 文本：例如在对应段落后追加 `[[OCR]] ...`，并在 payload 标记 `ocr=true`、`resource_id`、`bbox(可选)`。

> OCR 引擎建议（中文友好）：

- 图片：PaddleOCR / RapidOCR（通常比 Tesseract 对中文更省心）
- PDF：优先 PyMuPDF 提取可选文本；若是扫描件再走 OCR（逐页转图片 OCR）

### 5) `embedder`：本地 OpenAI 兼容 embedding（Qwen）

- 统一用 OpenAI SDK/兼容请求：`POST /v1/embeddings`
- embedding 服务你可以：
  - vLLM OpenAI 兼容 server（支持 embeddings endpoint）。([vLLM](https://docs.vllm.com.cn/en/latest/serving/openai_compatible_server/?utm_source=chatgpt.com))
  - 或 Qwen 官方仓库的 OpenAI 兼容服务实现（如果你已经在用那套）。([DeepWiki](https://deepwiki.com/QwenLM/Qwen/3.2-openai-compatible-api?utm_source=chatgpt.com))
- 关键：选一个**真正的 embedding 模型**（Qwen3-Embedding 这类）。([arXiv](https://arxiv.org/abs/2506.05176?utm_source=chatgpt.com))

### 6) `vector_store`：Qdrant 写入与查询

- 每个 chunk 一条 point：`id = hash(page_id + chunk_index + resource_sha?)`
- payload（强烈建议最少包含）：
  - `page_id, page_title, notebook_name, section_name`
  - `content_url`（用于前端“打开原文”）
  - `last_modified`
  - `deleted`（软删除）
  - `ocr` / `has_attachments` 等标志位
  - `text`（建议也存一份，方便前端 snippet）

### 7) `state_store`：同步状态与开关（很关键）

用 SQLite/Postgres 存：

- `pages`：`page_id → last_modified → content_hash → deleted`
- `resources`：`resource_sha → ocr_text → ocr_status`
- `settings`：
  - `auto_sync_enabled`（你要的开关）
  - `ocr_enabled`（也建议做开关）
  - `sync_interval_minutes`（默认 30）
  - `sync_max_pages_per_run`（测试期限制用，防“吞库”）
  - `sync_concurrency`（抓取/embedding 并发限制）

------

## 同步策略（兼顾“测试省 token”和“可增量”）

### 初次全量同步

1. 拉 notebooks/sections/pages（只选你自己的 notebooks）
2. 对每个 page：
   - 比对本地 `last_modified/content_hash`
   - 新/变更 → 拉 HTML → parse →（可选 OCR）→ embedding → upsert Qdrant
3. 记录 state（hash、时间）

### 增量同步（定时/手动共用一套逻辑）

- 按 section 列 pages 获取 `lastModifiedDateTime`
- 只处理 `last_modified` 变了的页面
- 删除/移动：
  - Graph 列表里找不到但本地存在 → `deleted=true`（软删除）
  - Qdrant 中同 page 的 chunk 也更新 `deleted=true`

### “测试省 token”的硬开关与限流

- **自动同步关闭时**：只有你调用手动接口才会跑 embedding/OCR
- 即使开了自动同步，也可以设置：
  - `sync_max_pages_per_run=10`（开发期默认）
  - OCR/embedding 并发 = 1～2
  - “仅同步元数据/不做 embedding”的 dry-run 模式（非常建议）

------

## 后端 API 设计（你要的接口都在这）

### 搜索

- `POST /search`
  - body: `{ "q": "...", "top_k": 20, "filters": {"notebook": "...", "section": "...", "deleted": false} }`
  - 返回：`[{page_title, snippet, score, content_url, last_modified, notebook, section}]`

### 同步（全量/增量）

- `POST /sync`
  - body: `{ "mode": "incremental" | "full", "dry_run": false, "max_pages": 10 }`
- `POST /sync/page/{page_id}` ✅你要的“手动同步某个页面”
  - body: `{ "dry_run": false, "with_ocr": true }`
  - 用于你验证：抓取/解析/OCR/embedding/Qdrant 全链路是否 OK

### 设置（后端开关）

- `GET /settings`

- `PUT /settings`

  - body 示例：

    ```json
    {
      "auto_sync_enabled": false,
      "ocr_enabled": true,
      "sync_interval_minutes": 30,
      "sync_max_pages_per_run": 10
    }
    ```

- （可选）`POST /settings/auto-sync/toggle`：前端一个按钮直接切

### 状态/调试

- `GET /health`
- `GET /sync/status`：最近一次同步时间、处理了多少页、失败原因
- `GET /pages/{page_id}`：查看该页被切分后的 chunk 数、OCR 状态、向量写入情况（调试神器）

------

## 前端（内网自用）要做的 UI

1. 搜索页

- 搜索框 + 过滤（notebook/section）+ 结果列表
- 每条结果：标题、snippet、score、更新时间、打开 OneNote 原文按钮

1. 同步控制面板（你提的“测试期必须有”）

- 自动同步开关（绑定 `auto_sync_enabled`）
- OCR 开关（绑定 `ocr_enabled`）
- “手动增量同步”按钮（调用 `POST /sync`）
- “手动同步某个页面”输入框 + 按钮（调用 `POST /sync/page/{page_id}`）
- 显示最近一次同步日志（成功/失败/消耗统计：处理页数、OCR 数、embedding 数）

------

## 部署（Linux，Docker Compose 推荐）

容器建议 4 个：

1. `qdrant`
2. `backend`（FastAPI + scheduler + OCR worker 可同进程/分进程）
3. `embedding`（vLLM OpenAI 兼容 server，加载 Qwen3-Embedding 模型）([vLLM](https://docs.vllm.com.cn/en/latest/serving/openai_compatible_server/?utm_source=chatgpt.com))
4. （可选）`frontend`

并配环境变量：

- `GRAPH_CLIENT_ID / GRAPH_TENANT / GRAPH_SCOPES`
- `EMBEDDINGS_BASE_URL / EMBEDDINGS_MODEL / EMBEDDINGS_API_KEY(如果你设了)`
- `QDRANT_URL / QDRANT_COLLECTION`
- `AUTO_SYNC_ENABLED=false`（开发默认关）
- `SYNC_MAX_PAGES_PER_RUN=10`

------

## 我这里还会默认帮你做的“防踩坑”设计（很值）

- **OCR/Embedding 去重缓存**：资源 sha 一样就不重复跑
- **分阶段写入**：先入库 state（抓到页面）→ parse → OCR → embedding → upsert
  任何一步失败都能重试，不会把库搞乱
- **幂等 upsert**：同一个 `(page_id, chunk_index, resource_sha)` 生成稳定 point_id，重复同步不会生成重复向量
- **软删除**：不丢数据，方便回滚

------

如果你认可这个计划，我下一条就可以直接给你：

- 后端目录结构（FastAPI 工程骨架）
- Graph 抓取与增量同步的伪代码/关键实现点
- Qdrant collection schema（payload 字段与索引建议）
- OCR worker 的队列与缓存表设计
- docker-compose（qdrant + backend + vllm embedding + frontend）

（默认按 **Python（FastAPI）** 直接往下写。）
