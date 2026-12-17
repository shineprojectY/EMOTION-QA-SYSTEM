"""与 backend/mysql_store.py 约定相同的 MySQL 存储接口。"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

from .config import transaction


_DOCUMENT_FIELDS = (
    "doc_id, title, file_name, file_path, file_type, status, page_count, "
    "chunk_count, error_msg, created_at"
)


def _format_created_at(row: dict[str, Any]) -> dict[str, Any]:
    row["created_at"] = row["created_at"].isoformat(sep=" ", timespec="seconds")
    return row


def default_append_doc_id(file_name: str) -> str:
    return "add_" + hashlib.sha256(file_name.encode("utf-8")).hexdigest()[:32]


def authenticate_user(username: str, password: str) -> dict[str, str] | None:
    with transaction() as cursor:
        cursor.execute(
            "SELECT user_id, username, password_hash, role FROM users WHERE username = %s",
            (username,),
        )
        user = cursor.fetchone()
    if user is None:
        return None

    try:
        algorithm, iterations, salt, expected = user.pop("password_hash").split("$")
        if algorithm != "pbkdf2_sha256":
            return None
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    except ValueError:
        return None
    return user if hmac.compare_digest(digest.hex(), expected) else None


def list_documents(only_ready: bool = False) -> list[dict[str, Any]]:
    fields = ", ".join(f"d.{field}" for field in _DOCUMENT_FIELDS.split(", "))
    where = "WHERE d.status='READY' AND COALESCE(m.visibility,'current')='current'" if only_ready else ""
    with transaction() as cursor:
        cursor.execute(
            f"""SELECT {fields}, COALESCE(m.root_id,d.doc_id) AS root_id,
                       COALESCE(m.visibility,'current') AS visibility, COALESCE(m.topic,'') AS topic
                FROM documents d LEFT JOIN document_metadata m ON m.doc_id=d.doc_id
                {where} ORDER BY d.created_at DESC, d.doc_id ASC"""
        )
        return [_format_created_at(row) for row in cursor.fetchall()]


def get_document(doc_id: str) -> dict[str, Any] | None:
    with transaction() as cursor:
        cursor.execute(f"SELECT {_DOCUMENT_FIELDS} FROM documents WHERE doc_id = %s", (doc_id,))
        row = cursor.fetchone()
    return _format_created_at(row) if row is not None else None


def find_document_by_filename(file_name: str) -> dict[str, Any] | None:
    with transaction() as cursor:
        cursor.execute(f"SELECT {_DOCUMENT_FIELDS} FROM documents WHERE file_name = %s", (file_name,))
        row = cursor.fetchone()
    return _format_created_at(row) if row is not None else None


def upsert_document(
    doc_id: str,
    title: str,
    file_name: str,
    file_path: str,
    file_type: str,
    status: str = "PROCESSING",
    page_count: int = 0,
    chunk_count: int = 0,
    error_msg: str | None = None,
    version_root: str | None = None,
) -> dict[str, Any]:
    fields = (title or Path(file_name).stem, file_path, file_type, status, page_count, chunk_count, error_msg)
    with transaction() as cursor:
        inserted = cursor.execute(
            """INSERT INTO documents
                 (doc_id, file_name, title, file_path, file_type, status, page_count, chunk_count, error_msg)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE doc_id = documents.doc_id""",
            (doc_id, file_name, *fields),
        )
        effective_id = doc_id
        if not inserted:
            cursor.execute(
                "SELECT doc_id, file_name FROM documents WHERE doc_id = %s OR file_name = %s FOR UPDATE",
                (doc_id, file_name),
            )
            matches = cursor.fetchall()
            if len(matches) != 1 or matches[0]["file_name"] != file_name:
                raise ValueError("资料编号已对应其他文件")
            # Milvus 回传的编号可能已由另一次调用写入台账。
            effective_id = matches[0]["doc_id"]
            cursor.execute(
                """UPDATE documents SET title = %s, file_path = %s, file_type = %s, status = %s,
                          page_count = %s, chunk_count = %s, error_msg = %s
                   WHERE doc_id = %s""",
                (*fields, effective_id),
            )
        if version_root:
            cursor.execute(
                """INSERT INTO document_metadata(doc_id, root_id, visibility) VALUES (%s,%s,'draft')
                   ON DUPLICATE KEY UPDATE doc_id=document_metadata.doc_id""",
                (effective_id, version_root),
            )
        cursor.execute(f"SELECT {_DOCUMENT_FIELDS} FROM documents WHERE doc_id = %s", (effective_id,))
        return _format_created_at(cursor.fetchone())


def rekey_document(old_doc_id: str, new_doc_id: str) -> None:
    if old_doc_id == new_doc_id:
        return
    with transaction() as cursor:
        cursor.execute("UPDATE documents SET doc_id = %s WHERE doc_id = %s", (new_doc_id, old_doc_id))


def save_qa_turn(
    user_id: str,
    session_id: str,
    turn_id: str,
    question: str,
    mode: str,
    status: str,
    answer: str | None,
    notice: str | None,
    evidences: list[dict[str, Any]],
    timing_ms: dict[str, int],
) -> dict[str, Any]:
    with transaction() as cursor:
        cursor.execute(
            """INSERT INTO qa_turns
                 (turn_id, user_id, session_id, question, mode, status, answer, notice, timing_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (turn_id, user_id, session_id, question, mode, status, answer, notice, json.dumps(timing_ms)),
        )
        if evidences:
            cursor.executemany(
                """INSERT INTO qa_evidences
                     (turn_id, evidence_no, chunk_id, doc_id, source, page, score, score_type, ranks, excerpt)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (turn_id, item["id"], item["chunk_id"], item["doc_id"], item["source"], item.get("page"),
                     item["score"], item["score_type"],
                     json.dumps(item["ranks"]) if item.get("ranks") is not None else None, item["excerpt"])
                    for item in evidences
                ],
            )
        cursor.execute("SELECT created_at FROM qa_turns WHERE turn_id = %s", (turn_id,))
        created_at = cursor.fetchone()["created_at"]
    return _format_created_at({
        "user_id": user_id, "session_id": session_id, "turn_id": turn_id,
        "question": question, "mode": mode, "status": status, "answer": answer,
        "notice": notice, "evidences": evidences, "timing_ms": timing_ms, "created_at": created_at,
    })


def list_qa_history(user_id: str, session_id: str | None = None) -> list[dict[str, Any]]:
    where = "t.user_id = %s"
    params = (user_id,)
    if session_id:
        where += " AND t.session_id = %s"
        params += (session_id,)

    with transaction() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cursor.execute(
            f"""SELECT t.user_id, t.session_id, t.turn_id, t.question, t.mode, t.status,
                       t.answer, t.notice, t.timing_ms, t.created_at
                FROM qa_turns t WHERE {where} ORDER BY t.created_at DESC, t.turn_id DESC""",
            params,
        )
        turns = {row["turn_id"]: _format_created_at(row) for row in cursor.fetchall()}
        if not turns:
            return []
        for row in turns.values():
            row["timing_ms"] = json.loads(row["timing_ms"])
            row["evidences"] = []

        cursor.execute(
            f"""SELECT e.turn_id, e.evidence_no AS id, e.chunk_id, e.doc_id, e.source,
                       e.page, e.score, e.score_type, e.ranks, e.excerpt
                FROM qa_evidences e JOIN qa_turns t ON e.turn_id = t.turn_id
                WHERE {where} ORDER BY e.turn_id, e.evidence_no""",
            params,
        )
        for evidence in cursor.fetchall():
            turn_id = evidence.pop("turn_id")
            if evidence["ranks"] is not None:
                evidence["ranks"] = json.loads(evidence["ranks"])
            turns[turn_id]["evidences"].append(evidence)
    return list(turns.values())


def clear_session(user_id: str, session_id: str) -> int:
    with transaction() as cursor:
        return cursor.execute(
            "DELETE FROM qa_turns WHERE user_id = %s AND session_id = %s", (user_id, session_id)
        )


def metadata_document(doc_id: str) -> dict | None:
    with transaction() as cursor:
        cursor.execute(
            """SELECT d.doc_id, d.status, COALESCE(m.root_id, d.doc_id) AS root_id,
                      COALESCE(m.visibility, 'current') AS visibility, COALESCE(m.topic, '') AS topic
               FROM documents d LEFT JOIN document_metadata m ON d.doc_id = m.doc_id
               WHERE d.doc_id = %s""", (doc_id,),
        )
        return cursor.fetchone()


def change_document(doc_id: str, action: str, topic: str | None) -> dict:
    doc = metadata_document(doc_id)
    if doc is None:
        raise KeyError(doc_id)
    with transaction() as cursor:
        # Publishing or withdrawing any version of a title locks the same root row.
        cursor.execute("SELECT doc_id FROM documents WHERE doc_id = %s FOR UPDATE", (doc["root_id"],))
        cursor.execute("SELECT status FROM documents WHERE doc_id = %s FOR UPDATE", (doc_id,))
        if action == "publish" and cursor.fetchone()["status"] != "READY":
            raise ValueError("只有入库成功的版本才能发布")
        if action == "publish":
            cursor.execute(
                """INSERT INTO document_metadata(doc_id, root_id, visibility)
                   VALUES (%s, %s, 'archived')
                   ON DUPLICATE KEY UPDATE visibility = 'archived'""",
                (doc["root_id"], doc["root_id"]),
            )
            cursor.execute("UPDATE document_metadata SET visibility='archived' WHERE root_id=%s", (doc["root_id"],))
        if action in {"publish", "archive"}:
            cursor.execute(
                """INSERT INTO document_metadata(doc_id, root_id, visibility) VALUES (%s,%s,%s)
                   ON DUPLICATE KEY UPDATE visibility=VALUES(visibility)""",
                (doc_id, doc["root_id"], "current" if action == "publish" else "archived"),
            )
        if topic is not None:
            cursor.execute(
                """INSERT INTO document_metadata(doc_id, root_id, topic) VALUES (%s,%s,%s)
                   ON DUPLICATE KEY UPDATE topic=VALUES(topic)""", (doc_id, doc["root_id"], topic),
            )
    return metadata_document(doc_id)


def find_owned_evidence(user_id: str, turn_id: str, evidence_no: int) -> dict | None:
    with transaction() as cursor:
        cursor.execute(
            """SELECT e.evidence_no AS id, e.doc_id, e.chunk_id, e.source, e.page, e.excerpt
               FROM qa_evidences e JOIN qa_turns t ON t.turn_id=e.turn_id
               WHERE t.user_id=%s AND t.turn_id=%s AND e.evidence_no=%s""",
            (user_id, turn_id, evidence_no),
        )
        return cursor.fetchone()


def list_favorites(user_id: str) -> list[dict]:
    with transaction() as cursor:
        cursor.execute(
            """SELECT f.doc_id, f.chunk_id, f.evidence, d.title, d.file_name,
                      d.status, COALESCE(m.visibility,'current') AS visibility
               FROM favorites f JOIN documents d ON d.doc_id=f.doc_id
               LEFT JOIN document_metadata m ON m.doc_id=d.doc_id
               WHERE f.user_id=%s ORDER BY d.title, f.chunk_id""", (user_id,),
        )
        rows = cursor.fetchall()
        for row in rows:
            if row["evidence"]:
                row["evidence"] = json.loads(row["evidence"])
        return rows


def save_favorite(user_id: str, doc_id: str, chunk_id: str, evidence: dict | None) -> None:
    with transaction() as cursor:
        cursor.execute(
            """INSERT INTO favorites(user_id,doc_id,chunk_id,evidence) VALUES (%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE evidence=VALUES(evidence)""",
            (user_id, doc_id, chunk_id, json.dumps(evidence) if evidence else None),
        )


def remove_favorite(user_id: str, doc_id: str, chunk_id: str) -> None:
    with transaction() as cursor:
        cursor.execute("DELETE FROM favorites WHERE user_id=%s AND doc_id=%s AND chunk_id=%s", (user_id, doc_id, chunk_id))


def add_feedback(user_id: str, doc_id: str, chunk_id: str, message: str) -> int:
    with transaction() as cursor:
        cursor.execute(
            "INSERT INTO feedback(user_id,doc_id,chunk_id,message) VALUES (%s,%s,%s,%s)",
            (user_id, doc_id, chunk_id, message),
        )
        return cursor.lastrowid


def list_feedback(user_id: str | None = None) -> list[dict]:
    with transaction() as cursor:
        if user_id is None:
            cursor.execute("SELECT * FROM feedback ORDER BY feedback_id DESC")
        else:
            cursor.execute("SELECT * FROM feedback WHERE user_id=%s ORDER BY feedback_id DESC", (user_id,))
        return [_format_created_at(row) for row in cursor.fetchall()]


def resolve_feedback(feedback_id: int) -> bool:
    with transaction() as cursor:
        cursor.execute("SELECT feedback_id FROM feedback WHERE feedback_id=%s FOR UPDATE", (feedback_id,))
        if cursor.fetchone() is None:
            return False
        cursor.execute("UPDATE feedback SET status='resolved' WHERE feedback_id=%s", (feedback_id,))
        return True


def can_read_historical_source(user_id: str, doc_id: str) -> bool:
    with transaction() as cursor:
        cursor.execute(
            """SELECT EXISTS(SELECT 1 FROM qa_evidences e JOIN qa_turns t ON e.turn_id=t.turn_id
                             WHERE t.user_id=%s AND e.doc_id=%s)
                   OR EXISTS(SELECT 1 FROM favorites WHERE user_id=%s AND doc_id=%s) AS allowed""",
            (user_id, doc_id, user_id, doc_id),
        )
        return bool(cursor.fetchone()["allowed"])
