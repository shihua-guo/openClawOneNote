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


下面给你一套**可直接开工的“工程骨架 + 核心伪代码/关键点 + Qdrant schema + OCR 队列/缓存表 + docker-compose”**。我按你之前的设定：**个人 OneDrive + 只索引自己的 notebooks + 本地 OpenAI 兼容 embedding（Qwen）+ 第一期开 OCR + 自动同步可开关 + 手动同步单页接口**来设计。

---

## 1) 后端目录结构（FastAPI 工程骨架）

```text
onenote-kb/
├─ backend/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ core/
│  │  │  ├─ config.py              # env/配置加载
│  │  │  ├─ logging.py
│  │  │  ├─ scheduler.py           # 自动同步开关 + 定时任务
│  │  │  └─ security.py            # 可选：sync 接口 token 校验
│  │  ├─ api/
│  │  │  ├─ deps.py                # DB、Qdrant、Graph client 注入
│  │  │  ├─ routes/
│  │  │  │  ├─ search.py           # POST /search
│  │  │  │  ├─ sync.py             # POST /sync, POST /sync/page/{id}
│  │  │  │  ├─ settings.py         # GET/PUT /settings
│  │  │  │  └─ status.py           # GET /health, /sync/status, /logs
│  │  ├─ db/
│  │  │  ├─ session.py             # SQLAlchemy engine/session
│  │  │  ├─ models.py              # ORM 模型
│  │  │  └─ migrations/            # 可选：Alembic
│  │  ├─ services/
│  │  │  ├─ graph_auth.py          # MSAL device code flow + token cache
│  │  │  ├─ graph_onenote.py       # 列表/拉 content/下载资源
│  │  │  ├─ parse_onenote.py       # HTML -> text/markdown + resource 提取
│  │  │  ├─ chunking.py            # 分块策略
│  │  │  ├─ ocr/
│  │  │  │  ├─ worker.py           # OCR worker（后台循环取队列）
│  │  │  │  ├─ engines.py          # PaddleOCR / RapidOCR / PDF 文本提取
│  │  │  │  └─ pipeline.py         # 资源去重、缓存命中逻辑
│  │  │  ├─ embeddings.py          # OpenAI 兼容 /v1/embeddings 客户端
│  │  │  ├─ qdrant_store.py        # collection 创建、upsert、search
│  │  │  └─ sync_manager.py        # 同步总控（full/incremental/page）
│  │  ├─ utils/
│  │  │  ├─ hashing.py             # stable ids / sha256
│  │  │  ├─ time.py
│  │  │  └─ retry.py
│  │  └─ tests/
│  ├─ pyproject.toml
│  ├─ Dockerfile
│  └─ .env.example
├─ frontend/                        # 你要英文 UI（Next.js/React 任意）
│  ├─ src/
│  ├─ Dockerfile
│  └─ .env.example
└─ docker-compose.yml
```

---

## 2) Graph 抓取与增量同步：伪代码 + 关键实现点

### 2.1 核心数据流（full / incremental / single-page 复用）

* “列 pages（轻量元数据）” 和 “拉 page content（重）”分开
* 增量只对 **lastModifiedDateTime** 变化的 page 拉 content + 重新索引
* **资源（图片/PDF）**单独下载 → `sha256` 去重 → OCR 缓存复用 → 拼回正文 chunk

### 2.2 OneNote 列表与分页（关键点）

Graph 返回经常带 `@odata.nextLink`，必须循环翻页。

```python
async def list_pages_by_section(section_id):
    url = f"/me/onenote/sections/{section_id}/pages?$select=id,title,lastModifiedDateTime,createdDateTime,contentUrl"
    while url:
        data = await graph_get(url)
        for p in data["value"]:
            yield p
        url = data.get("@odata.nextLink")  # 可能是完整 URL，需兼容
```

### 2.3 增量同步（按 section 遍历 pages）

```python
async def sync_incremental(max_pages: int | None):
    # 0) 读 settings
    s = db.get_settings()
    if not s.auto_sync_enabled and running_from_scheduler:
        return

    # 1) 列 notebooks/sections（只要你自己的：me/onenote/notebooks）
    notebooks = await graph.list_notebooks()
    for nb in notebooks:
        sections = await graph.list_sections(nb["id"])
        for sec in sections:
            async for page_meta in graph.list_pages_by_section(sec["id"]):
                # 2) 只同步你自己的 notebooks：如果要强约束，可在这里匹配 nb.id 白名单
                # 3) 增量判断
                state = db.get_page_state(page_meta["id"])
                if state and state.last_modified == page_meta["lastModifiedDateTime"] and not state.force_resync:
                    continue

                # 4) 同步上限（开发期防止吞库）
                if max_pages is not None and processed >= max_pages:
                    return

                await sync_one_page(page_meta["id"], with_ocr=s.ocr_enabled)
                processed += 1
```

### 2.4 单页同步（你要的测试接口）

`POST /sync/page/{page_id}` 直接走同一个 `sync_one_page(...)`：

```python
async def sync_one_page(page_id: str, with_ocr: bool):
    # A) 拉页面 HTML
    html = await graph.get_page_content_html(page_id)

    # B) parse：提取文本 + 资源列表（图片、PDF）
    doc = parse_onenote_html(html)  # returns: title, paragraphs, resources[]

    # C) OCR（可开关 + 去重缓存）
    if with_ocr:
        ocr_texts = await ocr_pipeline.process_resources(doc.resources)
        doc.text = merge_ocr_into_text(doc.text, ocr_texts)

    # D) chunking
    chunks = chunker.split(doc.text, meta={...page meta...})

    # E) embeddings（批量）
    vectors = await embedder.embed([c.text for c in chunks])

    # F) upsert Qdrant（稳定 id，幂等覆盖）
    points = []
    for i, c in enumerate(chunks):
        pid = stable_point_id(page_id, i)   # sha1/uuid5
        points.append({
          "id": pid,
          "vector": vectors[i],
          "payload": {
            "source": "onenote",
            "page_id": page_id,
            "page_title": doc.title,
            "notebook": doc.notebook_name,
            "section": doc.section_name,
            "chunk_index": i,
            "text": c.text,
            "content_url": doc.content_url,
            "last_modified": doc.last_modified,
            "deleted": False,
            "has_ocr": with_ocr and bool(doc.resources),
          }
        })
    await qdrant.upsert(points)

    # G) 更新状态表
    db.upsert_page_state(page_id, last_modified=doc.last_modified, content_hash=sha256(html))
```

### 2.5 软删除策略（关键点）

增量时如果你“列到的 pages”集合里缺了某个 page_id（之前存在），就：

* DB 标记 `deleted=1`
* Qdrant 同 page 的所有 points：payload `deleted=true`（不物理删除）

---

## 3) Qdrant collection schema（payload 字段与索引建议）

### 3.1 Point 结构（每个 chunk 一个 point）

* **vector**：embedding 向量
* **payload**（建议最少字段）：

```json
{
  "source": "onenote",
  "page_id": "string",
  "page_title": "string",
  "notebook": "string",
  "section": "string",
  "chunk_index": 0,
  "text": "string",
  "content_url": "string",
  "last_modified": "2026-02-26T12:34:56Z",
  "deleted": false,
  "has_ocr": true
}
```

> `text` 放 payload 里是为了前端直接展示 snippet（省一次回源 DB）。如果你担心 payload 过大，也可以把全文放 SQLite，只在 payload 放 snippet。

### 3.2 Collection 创建（示例）

> `VECTOR_SIZE` 取决于你选的 Qwen embedding 模型维度（这里用占位符）。

```bash
curl -X PUT "http://qdrant:6333/collections/onenote_chunks" \
  -H "Content-Type: application/json" \
  -d '{
    "vectors": { "size": VECTOR_SIZE, "distance": "Cosine" }
  }'
```

### 3.3 Payload 索引建议（过滤 + 排序友好）

建议创建索引的字段：

* `page_id`（keyword）
* `notebook`（keyword）
* `section`（keyword）
* `deleted`（bool）
* `last_modified`（datetime / keyword 视版本能力）

示例（Qdrant API）：

```bash
# notebook
curl -X PUT "http://qdrant:6333/collections/onenote_chunks/index" \
  -H "Content-Type: application/json" \
  -d '{"field_name":"notebook","field_schema":"keyword"}'

# section
curl -X PUT "http://qdrant:6333/collections/onenote_chunks/index" \
  -H "Content-Type: application/json" \
  -d '{"field_name":"section","field_schema":"keyword"}'

# page_id
curl -X PUT "http://qdrant:6333/collections/onenote_chunks/index" \
  -H "Content-Type: application/json" \
  -d '{"field_name":"page_id","field_schema":"keyword"}'

# deleted
curl -X PUT "http://qdrant:6333/collections/onenote_chunks/index" \
  -H "Content-Type: application/json" \
  -d '{"field_name":"deleted","field_schema":"bool"}'
```

---

## 4) OCR worker：队列与缓存表设计（SQLite 版，简单好用）

你要 OCR 又要省 token/算力，核心就是 **“资源哈希去重 + OCR 结果缓存 + job 队列”**。

### 4.1 表设计（DDL）

```sql
-- 全局设置：自动同步开关、OCR 开关、开发期限制
CREATE TABLE IF NOT EXISTS settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  auto_sync_enabled INTEGER NOT NULL DEFAULT 0,
  ocr_enabled INTEGER NOT NULL DEFAULT 1,
  sync_interval_minutes INTEGER NOT NULL DEFAULT 30,
  sync_max_pages_per_run INTEGER NOT NULL DEFAULT 10,
  require_sync_token INTEGER NOT NULL DEFAULT 0,
  sync_token TEXT
);

-- 页面状态：增量判断、软删除
CREATE TABLE IF NOT EXISTS pages_state (
  page_id TEXT PRIMARY KEY,
  last_modified TEXT,
  content_hash TEXT,
  deleted INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

-- 资源缓存：同一资源 sha256 只 OCR 一次
CREATE TABLE IF NOT EXISTS resources_cache (
  sha256 TEXT PRIMARY KEY,
  mime_type TEXT,
  byte_size INTEGER,
  ocr_text TEXT,
  ocr_engine TEXT,
  ocr_lang TEXT,
  status TEXT NOT NULL,          -- PENDING | DONE | FAILED
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- OCR Job 队列：worker 从这里取任务
CREATE TABLE IF NOT EXISTS ocr_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  page_id TEXT NOT NULL,
  resource_url TEXT NOT NULL,    -- Graph 下载用（或已下载的本地路径）
  sha256 TEXT,                   -- 下载后计算并回填
  mime_type TEXT,
  status TEXT NOT NULL,          -- QUEUED | RUNNING | DONE | FAILED
  priority INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 3,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ocr_jobs_status_priority
  ON ocr_jobs(status, priority, created_at);

-- 同步运行记录：前端 Status/Logs 页展示
CREATE TABLE IF NOT EXISTS sync_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_type TEXT NOT NULL,        -- incremental | full | single_page
  page_id TEXT,
  dry_run INTEGER NOT NULL DEFAULT 0,
  with_ocr INTEGER NOT NULL DEFAULT 1,
  pages_processed INTEGER NOT NULL DEFAULT 0,
  chunks_upserted INTEGER NOT NULL DEFAULT 0,
  ocr_items_processed INTEGER NOT NULL DEFAULT 0,
  embeddings_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,          -- RUNNING | SUCCESS | FAILED
  error TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT
);
```

### 4.2 OCR worker 工作逻辑（关键点）

* 取 `QUEUED` job → 标记 `RUNNING`
* 下载资源 → 算 sha256
* 查 `resources_cache`：

  * `DONE`：直接复用
  * 否则执行 OCR → 写入 cache → job `DONE`
* 失败重试：`attempts+1`，超过 `max_attempts` 标记 `FAILED`

伪代码：

```python
async def ocr_worker_loop():
    while True:
        job = db.pop_next_ocr_job()  # QUEUED -> RUNNING 原子更新
        if not job:
            await asyncio.sleep(0.5)
            continue

        try:
            data, mime = await graph.download_resource(job.resource_url)
            sha = sha256(data)

            cached = db.get_resource_cache(sha)
            if cached and cached.status == "DONE":
                db.mark_job_done(job.id, sha, mime)
                continue

            text = await ocr_engine.run(data, mime_type=mime, lang="zh+en")
            db.upsert_resource_cache(sha, mime, len(data), text, status="DONE")
            db.mark_job_done(job.id, sha, mime)

        except Exception as e:
            db.mark_job_failed_or_retry(job.id, str(e))
```

---

## 5) docker-compose（qdrant + backend + vllm embedding + frontend）

下面给你一个**能跑的 compose**，embedding 服务按 vLLM OpenAI 兼容方式写（你也可以替换成你自己的 OpenAI 兼容 Qwen embedding 服务）。

> 说明：vLLM 是否用 GPU 取决于你的机器。这里给一个默认 GPU 版本；如果你没 GPU，把 embedding service 换成你自己的 CPU 兼容服务即可。

```yaml
version: "3.9"

services:
  qdrant:
    image: qdrant/qdrant:latest
    ports:
      - "6333:6333"
      - "6334:6334"
    volumes:
      - qdrant_data:/qdrant/storage
    restart: unless-stopped

  backend:
    build: ./backend
    env_file:
      - ./backend/.env
    depends_on:
      - qdrant
      - embedding
    ports:
      - "8000:8000"
    volumes:
      - backend_data:/data              # sqlite、token cache、临时文件
    restart: unless-stopped

  # Embedding server (OpenAI-compatible)
  # 你需要把 Qwen embedding 模型换成你实际使用的，比如 Qwen3-Embedding-0.6B / 4B 等
  embedding:
    image: vllm/vllm-openai:latest
    command: >
      --model /models/Qwen-Embedding
      --served-model-name qwen-embedding
      --host 0.0.0.0
      --port 8001
    ports:
      - "8001:8001"
    volumes:
      - ./models:/models:ro
    environment:
      - VLLM_LOGGING_LEVEL=INFO
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
    restart: unless-stopped

  frontend:
    build: ./frontend
    environment:
      - NEXT_PUBLIC_API_BASE=http://localhost:8000
    ports:
      - "3000:3000"
    depends_on:
      - backend
    restart: unless-stopped

volumes:
  qdrant_data:
  backend_data:
```

### backend/.env.example（关键环境变量）

```env
# Graph / MSAL
GRAPH_CLIENT_ID=YOUR_AZURE_APP_CLIENT_ID
GRAPH_TENANT=consumers
GRAPH_SCOPES=Notes.Read offline_access

# Storage
SQLITE_PATH=/data/app.db
TOKEN_CACHE_PATH=/data/msal_token_cache.bin

# Qdrant
QDRANT_URL=http://qdrant:6333
QDRANT_COLLECTION=onenote_chunks

# Embeddings (OpenAI-compatible)
EMBEDDINGS_BASE_URL=http://embedding:8001/v1
EMBEDDINGS_MODEL=qwen-embedding
EMBEDDINGS_API_KEY=EMPTY

# Defaults (dev-safe)
AUTO_SYNC_ENABLED=0
OCR_ENABLED=1
SYNC_INTERVAL_MINUTES=30
SYNC_MAX_PAGES_PER_RUN=10
REQUIRE_SYNC_TOKEN=0
SYNC_TOKEN=
```

---

## 下一步我建议你直接按这个顺序落地（不浪费时间）

1. 后端先把 `/settings`、`/sync/page/{page_id}`、`/search` 跑通（不启用 scheduler）。
2. Qdrant collection 初始化 + upsert 幂等 OK。
3. OCR worker 先只跑图片（PDF 先做可选文本提取），验证缓存去重。
4. 前端加开关（Auto Sync / OCR）+ 单页同步测试输入框。
5. 最后再开自动同步 scheduler（并默认 OFF）。

如果你想，我可以在你这个骨架基础上把 **`main.py`、各 route 的 request/response schema（Pydantic）**、以及 **sync_manager/ocr_pipeline 的具体代码模板**也补齐到“复制即用”的程度。
