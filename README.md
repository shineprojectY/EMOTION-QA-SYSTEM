# 大学生情绪与人际沟通问答系统 Demo

这个 Demo 用 Milvus 存储文档片段、向量和出处。输入中文问题后，可以查看相关原文片段和来源，或使用千问根据检索证据生成带引用的回答。

| 功能 | 入口 |
|---|---|
| 预览切块、首次建库、追加资料 | `build_kb.py` |
| 单次检索、集合状态、索引参数比较 | `search_cli.py` |
| 连续检索、千问证据问答 | `ask.py` |

## 在已验收的本机启动

如果当前机器已经配置项目专用 MySQL `db4`、Milvus、本地 BGE 模型和 `.venv-local`，每次演示前从项目根目录启动后端和前端。数据库容器已运行时可直接启动应用。Docker 服务停止时，先执行下列命令启动现有容器：

```sh
docker compose --env-file .env -f mysql_db/compose.yaml up -d --wait
docker compose up -d --wait standalone
```

终端一启动后端：

```sh
.venv-local/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

终端二启动前端：

```sh
npm run dev --prefix frontend
```

打开 <http://localhost:5173>。后端接口文档位于 <http://127.0.0.1:8001/docs>。该部署的 MySQL 端口是 `3308`，Milvus 端口是 `19530`。日常启动可直接使用现有资料和历史。结束演示时，在两个应用终端分别按 `Ctrl+C`。

## 网页使用

| 演示角色 | 用户名 | 密码 |
|---|---|---|
| 学生 | `student` | `123456` |
| 管理员 | `admin` | `admin123` |

**学生端**

1. 选择「混合检索」，输入“宿舍人际关系如何影响大学生心理健康？”并点击「检索」。如需缩小范围，可选文档、主题、文件类型和返回条数。「纯向量」用于查看语义相似度排名，「Qwen 问答」用于生成带证据编号的回答。
2. 点击任一证据卡片，查看资料、页码、片段和排名。对 PDF 可直接打开证据所在页，也可下载原件。证据详情中还可收藏证据或提交纠错反馈。
3. 在已有问答时勾选「结合上一问」继续追问。打开「历史」可回看问答及证据，也可清除选中的会话。「新会话」会重置当前输入与筛选。「收藏与反馈」列出已保存资料或证据及反馈状态。

**管理端**

1. 在「上传资料」选择本机 PDF、TXT 或 Markdown（`.md`），单文件选择后自动导入。文件上限为 50 MB。批量上传先选择多个文件，再点击「批量上传并入库」。
2. 在「文档列表」查看导入状态。独立资料入库成功后可供学生检索。失败时查看原因，修复后点击「重试」。同名不同内容请改用新文件名。
3. 上传资料新版本时，在上传页关联原版本，并使用不同的文件名。确认新版本入库成功后，在文档列表点击「发布」。可以下架当前资料，或重新发布可用的历史版本。文档列表还可维护主题，「读者反馈」用于处理用户提交的纠错意见。

## 首次部署 Web 系统

默认入口为 Vue → FastAPI → MySQL 与 Milvus；问答模式在检索后调用千问。以下命令从仓库根目录运行，使用同一个 Python 虚拟环境。准备 Node.js（满足 frontend 锁定的 Vite 版本）、Docker Compose 和 Python 3.11。

1. 首次部署将 `.env.example` 复制为 `.env`，填写 MySQL 业务密码与 root 密码。云端千问问答需填写 `DASHSCOPE_API_KEY`、百炼兼容端点 `QWEN_BASE_URL` 和模型名。选择 `EMB_BACKEND=siliconflow` 时另需填写 `SILICONFLOW_API_KEY`。选择本地 BGE 时需安装 `sentence-transformers`，配置本机模型路径和向量维度。已有数据库可直接填写其连接信息，并依序执行 `mysql_db/sql` 中的四个初始化脚本。
2. 安装依赖，启动两个数据库，初建知识库并将真实资料编号同步到业务库。

```sh
python -m pip install -r requirements.txt -r backend/requirements.txt
docker compose --env-file .env -f mysql_db/compose.yaml up -d --wait
docker compose up -d --wait
python build_kb.py
python -m mysql_db.seed_documents
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

3. 在另一个终端运行前端。访问 http://localhost:5173 ，管理员用 admin / admin123 上传资料，学生用 student / 123456 检索、查看证据和历史。新增资料由上传接口自动登记。

```sh
npm ci --prefix frontend
npm run dev --prefix frontend
```

无外部模型凭据时，可用独立集合和业务库设置 `EMB_BACKEND=hash` 验证真实存储及混合检索，此配置下生成接口返回不可用并保留证据。使用 Milvus Lite 时额外安装 `milvus-lite`，把 `MILVUS_ENDPOINT` 指向本机可写的 .db 路径，跳过 Milvus Docker 启动命令。离线页面样例使用 `BACKEND_MOCK_KB=1` 和 `python -m mysql_db.seed_documents --mock`，业务数据仍保存在 MySQL，演示片段仅保存在内存。

以下为知识库命令行的独立使用方法。

## 快速开始

准备 Python、Docker 和 Docker Compose。Windows 可使用已启动的 Docker Desktop。在仓库根目录打开 PowerShell。

### 1. 启动 Milvus 并安装依赖

```powershell
docker compose up -d
docker compose ps
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

下文的 `python` 指安装了项目依赖的 Python。可以激活虚拟环境，或用 `.\.venv\Scripts\python.exe` 替换命令中的 `python`。等待 `standalone` 健康后再建库。默认 Milvus 地址是 `http://localhost:19530`，Attu 管理界面是 `http://localhost:8000`。

### 2. 配置向量化

编辑本地 `.env`。默认使用硅基流动的 BGE-M3，填写 `SILICONFLOW_API_KEY` 后即可使用该配置。

| 配置项 | 默认值或用途 |
|---|---|
| `MILVUS_ENDPOINT` | `http://localhost:19530` |
| `COLLECTION` | `kb_chunks` |
| `EMB_BACKEND` | `siliconflow`。也支持 `local` 或 `hash` |
| `EMB_MODEL` / `EMB_DIM` | `BAAI/bge-m3` / `1024`。更换模型时同步配置实际维度 |
| `SILICONFLOW_API_KEY` | 硅基流动 API 密钥 |
| `SILICONFLOW_BASE_URL` | 硅基流动接口地址，模板已提供 |

`local` 需要另外安装 `sentence-transformers`，并配置 `LOCAL_EMB_MODEL` 和对应维度。`hash` 使用伪向量，可离线验证建库与检索链路，语义检索和千问问答需要真实向量。首次建库、追加和查询应使用一致的编码配置。密钥只填在本地 `.env`。

### 3. 建库并检索

将可提取正文的 PDF、UTF-8 TXT 或 Markdown 文件放入 `corpus/` 的顶层。PDF 需要有可提取的文本层。

```powershell
python build_kb.py --dry-run
python build_kb.py
python search_cli.py stats
python search_cli.py search "和室友相处不来怎么办"
python ask.py
```

`--dry-run` 只预览页数和切块数量。`python build_kb.py` 创建初始集合。已有集合时，连接正式 MySQL 和 Milvus Standalone 后可运行 `python build_kb.py --rebuild`。它保留现有资料与片段编号，完整回读候选集合后在一个 MySQL 事务内更新统计并切换查询入口，旧 Milvus 集合保留。源文件或既有片段改变时应走新版本流程。

## 检索和资料回查

```powershell
python ask.py --doc doc03 --k 3
python search_cli.py search "宿舍矛盾" --mode dense --k 5
python search_cli.py sweep "宿舍矛盾"
```

| 参数 | 作用 |
|---|---|
| `--doc doc03` | 只查询指定文档。文档编号以当前库的输出为准 |
| `--k` | 最大返回条数，交互默认 3 条，单次查询默认 5 条 |
| `--mode hybrid` | 默认模式。将稠密向量检索和 BM25 结果按名次融合 |
| `--mode dense` | 只使用稠密向量检索 |
| `--ef` | 单次查询的向量检索候选搜索参数，可用 `sweep` 对比 |

结果会显示文本预览和来源文件。PDF 按输出的起始页回查，TXT 和 Markdown 可按文件与片段内容定位。当前 BM25 会扫描过滤范围内的片段，适用于小规模语料。

## 增量追加新资料

```powershell
python build_kb.py --append "corpus/新资料.pdf"
```

省略文件参数时，`--append` 扫描 `corpus/` 顶层。它保留已有资料，跳过已入库的相同片段，遇到同名内容冲突时停止追加。批次中断后可用同一命令重试补齐，已成功写入的片段可能提前被检索到。

## 千问证据问答

在本地 `.env` 填写 `DASHSCOPE_API_KEY`、百炼工作空间的 OpenAI 兼容 `QWEN_BASE_URL` 和模型名 `QWEN_MODEL`（例如 `qwen-plus`），然后运行：

```powershell
python ask.py --qwen
```

程序把当前问题和检索片段发送给千问。回答中的 `[1]` 对应终端里的第 1 条证据。即使命中多条，只要模型判断片段相关性弱或无法支撑所问结论，就提示「证据不足，无法回答」。服务错误或引用校验失败时，仍展示检索片段。引用校验会核对编号和原文摘录，证据能否支撑结论由模型判断。

## 常见问题

| 现象 | 检查方式 |
|---|---|
| 连不上 Milvus | 用 `docker compose ps` 检查健康状态，用 `docker compose logs standalone` 查看日志，并确认 `MILVUS_ENDPOINT` |
| 向量维度不匹配 | 对照实际编码模型与 `EMB_DIM`，确认现有集合也使用同一编码配置 |
| PDF 没有可导入片段 | 检查 PDF 是否能提取正文，用 `--dry-run` 检查切块结果 |
| 追加后搜不到 | 检查追加输出、集合配置和 `--doc` 过滤范围 |
| 千问回答暂不可用 | 核对密钥、接口地址和模型名，查看本轮检索片段是否有足够证据 |

使用结束后，可运行 `docker compose stop` 停止容器。

## ABCD 集成复测

`integration/` 下两份 Word 文档记录首次验收时的版本。完成接线后的结果见同目录以 ABCD 开头的四份复测记录。后端默认使用 MySQL；测试过程覆盖独立进程读取历史、浏览器单文件与批量上传、双路检索、下载原件与内容核对。千问兼容协议用本地模拟响应验证了正常引用及证据不足分支，真实模型质量仍需云端凭据与固定题集复测。

## 已有数据库升级与扫描资料

已有 MySQL 数据卷需依序执行 `mysql_db/sql/03-extended-features.sql` 与 `mysql_db/sql/04-knowledge-base.sql`。脚本可重复执行。问答删除依靠现有的外键级联清除引用，手工创建的应用账号还需 `DELETE` 权限。

在 macOS 上可运行 `bash tools/ocr_pdfs.sh corpus/FILE.pdf` 对扫描 PDF 做本地中文 OCR。缓存写入 `volumes/ocr`，以原文件 SHA-256 匹配；原 PDF 保留，检索片段仍指向原始页码。在后台上传同一原件即可用本机模型增量导入。原件改变后需重新生成缓存。
