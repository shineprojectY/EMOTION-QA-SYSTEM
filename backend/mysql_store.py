"""
组员 C（MySQL 业务数据库）对接文件。
C 完成建表后，只需将以下 8 个函数的内部实现替换为 PyMySQL 读写（保持入参与返回字典字段名不变）。
默认内置内存台账并自动扫描 corpus/ 现有语料，方便前端 A 在 MySQL 未启动时直接联调全部接口。
"""
from datetime import datetime
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional
from .config import ALLOWED_EXTENSIONS, CORPUS_DIR

_USERS: Dict[str, Dict[str, str]] = {
    "student": {"user_id": "u_stu_01", "username": "student", "password": "123456", "role": "student"},
    "admin": {"user_id": "u_adm_01", "username": "admin", "password": "admin123", "role": "admin"},
}

_DOCUMENTS: Dict[str, Dict[str, Any]] = {}
_QA_HISTORY: List[Dict[str, Any]] = []


def _seed_from_corpus() -> None:
    if _DOCUMENTS or not CORPUS_DIR.exists():
        return
    files = [p for p in sorted(CORPUS_DIR.iterdir()) if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS]
    for no, path in enumerate(files, start=1):
        doc_id = f"doc{no:02d}"
        _DOCUMENTS[doc_id] = {
            "doc_id": doc_id,
            "title": path.stem,
            "file_name": path.name,
            "file_path": str(path),
            "file_type": path.suffix.lower().lstrip("."),
            "status": "READY",
            "page_count": 0,
            "chunk_count": 0,
            "error_msg": None,
            "created_at": "2026-12-07 09:00:00",
        }


_seed_from_corpus()


def default_append_doc_id(file_name: str) -> str:
    """与 build_kb.py append_docs 保持完全一致的新增文档 doc_id 生成规则。"""
    return "add_" + hashlib.sha256(file_name.encode("utf-8")).hexdigest()[:32]


def authenticate_user(username: str, password: str) -> Optional[Dict[str, str]]:
    u = _USERS.get(username)
    if not u or u["password"] != password:
        return None
    return {"user_id": u["user_id"], "username": u["username"], "role": u["role"]}


def list_documents(only_ready: bool = False) -> List[Dict[str, Any]]:
    docs = list(_DOCUMENTS.values())
    if only_ready:
        docs = [d for d in docs if d["status"] == "READY"]
    return sorted(docs, key=lambda x: x["created_at"], reverse=True)


def get_document(doc_id: str) -> Optional[Dict[str, Any]]:
    return _DOCUMENTS.get(doc_id)


def find_document_by_filename(file_name: str) -> Optional[Dict[str, Any]]:
    for d in _DOCUMENTS.values():
        if d["file_name"] == file_name:
            return d
    return None


def upsert_document(
    doc_id: str,
    title: str,
    file_name: str,
    file_path: str,
    file_type: str,
    status: str = "PROCESSING",
    page_count: int = 0,
    chunk_count: int = 0,
    error_msg: Optional[str] = None,
) -> Dict[str, Any]:
    existing = _DOCUMENTS.get(doc_id)
    created_at = existing["created_at"] if existing else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    record = {
        "doc_id": doc_id,
        "title": title or Path(file_name).stem,
        "file_name": file_name,
        "file_path": file_path,
        "file_type": file_type,
        "status": status,
        "page_count": page_count,
        "chunk_count": chunk_count,
        "error_msg": error_msg,
        "created_at": created_at,
    }
    _DOCUMENTS[doc_id] = record
    return record


def rekey_document(old_doc_id: str, new_doc_id: str) -> None:
    if old_doc_id != new_doc_id and old_doc_id in _DOCUMENTS:
        rec = _DOCUMENTS.pop(old_doc_id)
        rec["doc_id"] = new_doc_id
        _DOCUMENTS[new_doc_id] = rec


def save_qa_turn(
    user_id: str,
    session_id: str,
    turn_id: str,
    question: str,
    mode: str,
    status: str,
    answer: Optional[str],
    notice: Optional[str],
    evidences: List[Dict[str, Any]],
    timing_ms: Dict[str, int],
) -> Dict[str, Any]:
    turn = {
        "user_id": user_id,
        "session_id": session_id,
        "turn_id": turn_id,
        "question": question,
        "mode": mode,
        "status": status,
        "answer": answer,
        "notice": notice,
        "evidences": evidences,
        "timing_ms": timing_ms,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    _QA_HISTORY.append(turn)
    return turn


def list_qa_history(user_id: str, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    items = [t for t in _QA_HISTORY if t["user_id"] == user_id]
    if session_id:
        items = [t for t in items if t["session_id"] == session_id]
    return items

def metadata_document(doc_id: str) -> Optional[Dict[str, Any]]:
    doc = get_document(doc_id)
    return {**doc, "visibility": "current", "root_id": doc_id} if doc else None
