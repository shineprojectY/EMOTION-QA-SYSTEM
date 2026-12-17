# MySQL 业务存储（组员 C）

`mysql_db` 与 `backend` 同级，负责用户角色、资料导入台账、问答轮次和引用快照。`mysql_store.py` 可以由其他 Python 模块直接调用。HTTP 接口由 B 提供，原文件存放在 `corpus/`，检索与问答由 D 提供。

## 初始化数据库

在仓库根目录使用 Python 3.10+ 和 MySQL 8.4。将 [配置项](../.env.example) 加入仓库根目录的 `.env`，填写 `MYSQL_PASSWORD` 和 `MYSQL_ROOT_PASSWORD`。`MYSQL_PORT` 是宿主机端口，默认 `3306`。

```powershell
python -m pip install -r mysql_db/requirements.txt
docker compose --env-file .env -f mysql_db/compose.yaml up -d --wait
docker compose --env-file .env -f mysql_db/compose.yaml ps
```

Docker 在空数据卷上依次执行 `sql/01-schema.sql`、`sql/02-demo-users.sql` 、`sql/03-extended-features.sql` 和 `sql/04-knowledge-base.sql`。容器使用独立命名卷，发布到宿主机回环地址。使用已安装的 MySQL 时，先创建 `MYSQL_DB` 对应的库，并在 `mysql` 客户端中选中该库后依次执行以下命令。业务账号运行时需要该库的 `SELECT`、`INSERT`、`UPDATE` 和 `DELETE` 权限。

```sql
SOURCE mysql_db/sql/01-schema.sql;
SOURCE mysql_db/sql/02-demo-users.sql;
SOURCE mysql_db/sql/03-extended-features.sql;
SOURCE mysql_db/sql/04-knowledge-base.sql;
```

| 联调账号 | 密码 | 角色 |
| --- | --- | --- |
| `student` | `123456` | `student` |
| `admin` | `admin123` | `admin` |

`users.password_hash` 保存带随机盐的 PBKDF2-HMAC-SHA256 哈希。正常登录仅返回 `user_id`、`username` 和 `role`。真实部署可按同一哈希格式维护自己的账号，并跳过演示账号脚本。

## 登记初建资料

在管理员开始上传前，按运行环境选择登记命令。

- 真实知识库。安装仓库根目录的 `requirements.txt`，在 D 完成初建后执行 `python -m mysql_db.seed_documents`。该命令读取当前活动 Milvus 集合中资料的实际编号、文件名、最大命中页码与片段数，然后对照本地 `corpus/` 登记为 `READY`。新增 `add_…` 资料也可同步。已存在的资料保留其登记状态；管理式重建完成时会同步更新 READY 的计数。
- 离线联调。执行 `python -m mysql_db.seed_documents --mock`，在联调库中登记随仓库提供的九份演示资料，页数和块数使用 `0`。`doc05` 和 `doc07` 与 `BACKEND_MOCK_KB=1` 中的引用保持一致。

重复执行会保留已登记资料的状态和时间。编号或文件名映射冲突时撤销当次登记。真实数据和离线演示数据使用各自的数据库；`file_path` 是后端可以访问的原文件绝对路径。

## 后端接入

默认后端直接调用 mysql_db.mysql_store。离线知识库模式也使用 MySQL 保存业务数据。

| 函数 | 调用效果 |
| --- | --- |
| `authenticate_user(username, password)` | 校验哈希，返回用户标识、用户名和角色，凭据错误返回 `None`。 |
| `list_documents(only_ready=False)` | 按创建时间倒序读取，学生路由传 `only_ready=True`。 |
| `get_document(doc_id)`、`find_document_by_filename(file_name)` | 按资料编号或精确文件名读取，缺失时返回 `None`。 |
| `upsert_document(...)` | 新建台账或更新状态、计数和错误，返回生效记录并保留原创建时间。 |
| `rekey_document(old_doc_id, new_doc_id)` | 用知识库返回的实际编号更新主键，目标编号冲突时事务回滚。 |
| `save_qa_turn(...)` | 同一事务写入问答轮次和全部引用，支持空引用和空回答。 |
| `list_qa_history(user_id, session_id=None)` | 查询本人历史，可按会话过滤，按时间和引用编号还原响应。 |
| `default_append_doc_id(file_name)` | 返回 `add_` 加文件名 SHA-256 的前 32 位，与 `build_kb.append_docs` 一致。 |

上传先登记 `PROCESSING`。知识库确认成功后写回实际编号、`READY` 及页数和块数。入库失败时写入 `FAILED` 和 `error_msg`。MySQL 事务覆盖每次台账写入，Milvus 的缺块补写由 D 的重试流程处理。问答事务失败时，轮次和引用一并回滚。引用保存当轮的 `doc_id`、`chunk_id`、摘录、页码和分数等字段，资料编号变更后仍可读取历史快照。

## 联调验收

按前述方式初始化演示资料并接入 B。启用 mock 知识库即可验证 MySQL 业务读写。

```powershell
python -m pip install -r backend/requirements.txt -r mysql_db/requirements.txt
$env:BACKEND_MOCK_KB = '1'
python -m uvicorn backend.main:app --port 8001
```

打开 `http://127.0.0.1:8001/docs`，按下列顺序验证。

1. `POST /api/auth/login` 分别登录学生和管理员，错误密码返回 `401`。后续请求使用 `Authorization: Bearer <token>`。
2. 用学生账号访问管理上传接口，预期 `403`。用管理员账号上传有效 TXT，检查 `GET /api/documents` 中的 `READY` 记录及计数。上传仅含空白的 TXT，管理员能读到 `FAILED` 及错误原因，学生列表仍只显示 `READY`。
3. 用学生账号向 `POST /api/qa/ask` 发送 `{"question":"和室友作息冲突怎么沟通？","doc_id":"doc07","session_id":"test_c"}`，再请求 `GET /api/qa/history?session_id=test_c`。核对轮次的 `status`、`answer`、`evidences` 和 `timing_ms`，由引用的 `doc_id` 请求 `GET /api/documents/doc07/file`。换管理员账号查询同名会话，预期只能读取管理员自己的记录。
4. 重启后端，再登录并查询同一历史，预期仍可读取原轮次和出处。另提一个当前资料无依据的问题，核对空引用列表及证据不足状态也能保留。

2026-12-13 在临时 MySQL 8.4.13 实例中验证了重复初始化、账号角色、资料失败后重试、会话隔离、重复证据导致的事务回滚，以及 MySQL 重启后的问答与引用回读。FastAPI 联调使用离线知识库桩，初建资料的编号和计数同步使用模拟 Milvus 行验证。
