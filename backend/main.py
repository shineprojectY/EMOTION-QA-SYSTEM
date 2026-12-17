import hashlib
from pathlib import Path
from typing import Optional
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from mysql_db import mysql_store
from . import kb_bridge
from .auth import create_token, get_current_user, require_admin
from .config import ALLOWED_EXTENSIONS, CORPUS_DIR, MAX_UPLOAD_BYTES
from .schemas import ApiResponse, AskRequest, DocumentChange, FeedbackRequest, LoginRequest, ReferenceRequest

app = FastAPI(
    title="大学生情绪与人际沟通问答系统 - 后端服务",
    version="1.0.0",
    description="第四组 B 组员后端接口：统一请求响应、学生/管理员权限校验，串联 MySQL(C) 与 Milvus+千问(D)。",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exc_handler(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"code": exc.status_code, "message": str(exc.detail), "data": None})


@app.exception_handler(RequestValidationError)
async def val_exc_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"code": 400, "message": "请求参数格式或长度不合法", "data": exc.errors()})


@app.get("/api/health", response_model=ApiResponse)
def health() -> ApiResponse:
    return ApiResponse(data={"status": "up"})


@app.post("/api/auth/login", response_model=ApiResponse)
def login(req: LoginRequest) -> ApiResponse:
    user = mysql_store.authenticate_user(req.username, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_token(user["user_id"], user["username"], user["role"])
    return ApiResponse(data={"token": token, "user": user})


@app.get("/api/auth/me", response_model=ApiResponse)
def me(user: dict = Depends(get_current_user)) -> ApiResponse:
    return ApiResponse(data={"user_id": user["user_id"], "username": user["username"], "role": user["role"]})


@app.get("/api/documents", response_model=ApiResponse)
def get_documents(user: dict = Depends(get_current_user)) -> ApiResponse:
    docs = mysql_store.list_documents(only_ready=(user.get("role") != "admin"))
    return ApiResponse(data={"items": docs, "total": len(docs)})


@app.post("/api/admin/documents/upload", response_model=ApiResponse)
def upload_document(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    version_of: Optional[str] = Form(default=None),
    _: dict = Depends(require_admin),
) -> ApiResponse:
    raw_name = Path(file.filename or "").name
    ext = Path(raw_name).suffix.lower()
    if not raw_name or ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件格式 {ext or '未知'}，仅支持 PDF、TXT、Markdown")

    body = file.file.read(MAX_UPLOAD_BYTES + 1)
    if not body:
        raise HTTPException(status_code=400, detail="上传文件为空")
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 50 MB 限制")

    with kb_bridge.catalog_write_lock():
        return save_uploaded_document(raw_name, ext, body, title, version_of)


def save_uploaded_document(raw_name: str, ext: str, body: bytes, title: str | None, version_of: str | None):
    existing = mysql_store.find_document_by_filename(raw_name)
    version_root = None
    if version_of:
        parent = mysql_store.metadata_document(version_of)
        if parent is None:
            raise HTTPException(status_code=404, detail="指定的原资料不存在")
        if existing:
            raise HTTPException(status_code=409, detail="新版本需要使用不同的文件名")
        version_root = parent["root_id"]

    save_path = CORPUS_DIR / raw_name
    if save_path.exists():
        old_hash = hashlib.sha256(save_path.read_bytes()).hexdigest()
        new_hash = hashlib.sha256(body).hexdigest()
        if old_hash != new_hash:
            raise HTTPException(status_code=409, detail=f"同名资料 {raw_name} 已存在且内容不同，请重命名后上传")
    else:
        save_path.write_bytes(body)

    doc_id = existing["doc_id"] if existing else mysql_store.default_append_doc_id(raw_name)
    file_type = ext.lstrip(".")
    doc = mysql_store.upsert_document(
        doc_id=doc_id,
        title=(title or "").strip() or Path(raw_name).stem,
        file_name=raw_name,
        file_path=str(save_path),
        file_type=file_type,
        status="PROCESSING",
        **({"version_root": version_root} if version_root else {}),
    )

    try:
        stats = kb_bridge.ingest_or_retry_file(save_path, expected_doc_id=doc_id, already_locked=True)
        mysql_store.rekey_document(doc_id, stats["doc_id"])
        updated = mysql_store.upsert_document(
            doc_id=stats["doc_id"],
            title=doc["title"],
            file_name=raw_name,
            file_path=str(save_path),
            file_type=file_type,
            status="READY",
            page_count=stats["page_count"],
            chunk_count=stats["chunk_count"],
            error_msg=None,
        )
        return ApiResponse(message="上传并增量入库成功", data=updated)
    except Exception as exc:
        updated = mysql_store.upsert_document(
            doc_id=doc_id,
            title=doc["title"],
            file_name=raw_name,
            file_path=str(save_path),
            file_type=file_type,
            status="FAILED",
            error_msg=str(exc),
        )
        return ApiResponse(code=500, message=f"资料入库失败：{exc}", data=updated)


@app.post("/api/admin/documents/{doc_id}/retry", response_model=ApiResponse)
def retry_document(doc_id: str, _: dict = Depends(require_admin)) -> ApiResponse:
    with kb_bridge.catalog_write_lock():
        return retry_saved_document(doc_id)


def retry_saved_document(doc_id: str):
    doc = mysql_store.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="指定资料不存在")
    fpath = Path(doc.get("file_path") or "")
    if not fpath.exists():
        raise HTTPException(status_code=400, detail="服务器上未找到原文件，请重新上传")

    try:
        stats = kb_bridge.ingest_or_retry_file(fpath, expected_doc_id=doc_id, already_locked=True)
        mysql_store.rekey_document(doc_id, stats["doc_id"])
        updated = mysql_store.upsert_document(
            doc_id=stats["doc_id"],
            title=doc["title"],
            file_name=doc["file_name"],
            file_path=str(fpath),
            file_type=doc["file_type"],
            status="READY",
            page_count=stats["page_count"],
            chunk_count=stats["chunk_count"],
            error_msg=None,
        )
        return ApiResponse(message="重试补写入库成功", data=updated)
    except Exception as exc:
        updated = mysql_store.upsert_document(
            doc_id=doc_id,
            title=doc["title"],
            file_name=doc["file_name"],
            file_path=str(fpath),
            file_type=doc["file_type"],
            status="FAILED",
            error_msg=str(exc),
        )
        return ApiResponse(code=500, message=f"重试失败：{exc}", data=updated)


@app.get("/api/documents/{doc_id}/file")
def get_document_file(doc_id: str, user: dict = Depends(get_current_user)):
    doc = mysql_store.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="资料不存在")
    if user["role"] != "admin":
        meta = mysql_store.metadata_document(doc_id)
        if doc["status"] != "READY" or (
            meta["visibility"] != "current"
            and (meta["visibility"] == "draft" or not mysql_store.can_read_historical_source(user["user_id"], doc_id))
        ):
            raise HTTPException(status_code=404, detail="该原文当前不可访问")
    fpath = Path(doc.get("file_path") or "")
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="原文件不存在")
    media_map = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8", "md": "text/markdown; charset=utf-8"}
    return FileResponse(path=str(fpath), media_type=media_map.get(doc["file_type"], "application/octet-stream"), filename=doc["file_name"])


@app.post("/api/qa/ask", response_model=ApiResponse)
def ask(req: AskRequest, user: dict = Depends(get_current_user)) -> ApiResponse:
    q = req.question.strip()
    if not q:
        raise HTTPException(status_code=400, detail="问题不能为空")
    allowed_docs = {
        doc["doc_id"] for doc in mysql_store.list_documents(only_ready=True)
        if (not req.topic or doc.get("topic") == req.topic)
        and (not req.file_type or doc["file_type"] == req.file_type)
    }
    if req.doc_id and req.doc_id not in allowed_docs:
        raise HTTPException(status_code=404, detail="所选限定资料不存在或尚未发布")

    previous_question = None
    if req.follow_up and req.session_id:
        history = mysql_store.list_qa_history(user["user_id"], req.session_id)
        if history:
            previous_question = history[0]["question"]

    try:
        result = kb_bridge.query_and_answer(
            question=q, doc_id=req.doc_id, mode=req.mode, top_k=req.top_k,
            allowed_doc_ids=allowed_docs, previous_question=previous_question, rerank_candidates=req.rerank,
        )
    except (Exception, SystemExit) as exc:
        raise HTTPException(status_code=503, detail=f"知识库检索服务暂不可用：{exc}") from exc

    session_id = req.session_id or f"sess_{uuid.uuid4().hex[:8]}"
    turn_id = f"turn_{uuid.uuid4().hex[:8]}"
    mysql_store.save_qa_turn(
        user_id=user["user_id"],
        session_id=session_id,
        turn_id=turn_id,
        question=q,
        mode=req.mode,
        status=result["status"],
        answer=result["answer"],
        notice=result["notice"],
        evidences=result["evidences"],
        timing_ms=result["timing_ms"],
    )
    return ApiResponse(data={"session_id": session_id, "turn_id": turn_id, "mode": req.mode, **result})


@app.get("/api/qa/history", response_model=ApiResponse)
def history(session_id: Optional[str] = Query(default=None), user: dict = Depends(get_current_user)) -> ApiResponse:
    items = mysql_store.list_qa_history(user_id=user["user_id"], session_id=session_id)
    return ApiResponse(data={"items": items, "total": len(items)})


@app.delete("/api/qa/history/{session_id}", response_model=ApiResponse)
def delete_history(session_id: str, user: dict = Depends(get_current_user)) -> ApiResponse:
    count = mysql_store.clear_session(user["user_id"], session_id)
    return ApiResponse(data={"deleted": count})


@app.patch("/api/admin/documents/{doc_id}", response_model=ApiResponse)
def change_document(doc_id: str, body: DocumentChange, _: dict = Depends(require_admin)) -> ApiResponse:
    try:
        return ApiResponse(data=mysql_store.change_document(doc_id, body.action, body.topic))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="资料不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def resolve_reference(body: ReferenceRequest, user_id: str) -> tuple[str, str, dict | None]:
    if body.turn_id and body.evidence_no:
        evidence = mysql_store.find_owned_evidence(user_id, body.turn_id, body.evidence_no)
        if evidence is not None:
            return evidence["doc_id"], evidence["chunk_id"], evidence
    elif body.doc_id:
        doc = mysql_store.metadata_document(body.doc_id)
        if doc and doc["status"] == "READY" and doc["visibility"] == "current":
            return body.doc_id, "", None
    raise HTTPException(status_code=404, detail="资料或证据不存在或不可访问")


@app.get("/api/favorites", response_model=ApiResponse)
def favorites(user: dict = Depends(get_current_user)) -> ApiResponse:
    return ApiResponse(data=mysql_store.list_favorites(user["user_id"]))


@app.post("/api/favorites", response_model=ApiResponse)
def add_favorite(body: ReferenceRequest, user: dict = Depends(get_current_user)) -> ApiResponse:
    doc_id, chunk_id, evidence = resolve_reference(body, user["user_id"])
    mysql_store.save_favorite(user["user_id"], doc_id, chunk_id, evidence)
    return ApiResponse(message="已收藏")


@app.delete("/api/favorites/{doc_id}", response_model=ApiResponse)
def delete_favorite(doc_id: str, chunk_id: str = "", user: dict = Depends(get_current_user)) -> ApiResponse:
    mysql_store.remove_favorite(user["user_id"], doc_id, chunk_id)
    return ApiResponse(message="已取消收藏")


@app.post("/api/feedback", response_model=ApiResponse)
def submit_feedback(body: FeedbackRequest, user: dict = Depends(get_current_user)) -> ApiResponse:
    message = body.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="反馈内容不能为空")
    doc_id, chunk_id, _ = resolve_reference(body, user["user_id"])
    return ApiResponse(data={"feedback_id": mysql_store.add_feedback(user["user_id"], doc_id, chunk_id, message)})


@app.get("/api/feedback", response_model=ApiResponse)
def feedback(user: dict = Depends(get_current_user)) -> ApiResponse:
    return ApiResponse(data=mysql_store.list_feedback(None if user["role"] == "admin" else user["user_id"]))


@app.patch("/api/admin/feedback/{feedback_id}", response_model=ApiResponse)
def process_feedback(feedback_id: int, _: dict = Depends(require_admin)) -> ApiResponse:
    if not mysql_store.resolve_feedback(feedback_id):
        raise HTTPException(status_code=404, detail="反馈不存在")
    return ApiResponse(message="反馈已处理")
