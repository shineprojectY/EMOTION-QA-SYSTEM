"""Publish a validated Milvus collection and its MySQL catalog atomically."""
from pathlib import Path

from pymysql.err import ProgrammingError
from .config import transaction


def current_collection(logical_name: str) -> str:
    try:
        with transaction() as cursor:
            cursor.execute("SELECT collection_name FROM knowledge_base WHERE logical_name=%s", (logical_name,))
            row = cursor.fetchone()
    except ProgrammingError as exc:
        if exc.args[0] != 1146:
            raise
        # Existing deployments may serve their original collection before migration.
        row = None
    return row["collection_name"] if row else logical_name


def publish_collection(logical_name: str, expected: str, target: str, records: list[tuple]) -> None:
    with transaction() as cursor:
        cursor.execute(
            """INSERT INTO knowledge_base (logical_name, collection_name) VALUES (%s, %s)
               ON DUPLICATE KEY UPDATE logical_name=knowledge_base.logical_name""",
            (logical_name, logical_name),
        )
        cursor.execute("SELECT collection_name FROM knowledge_base WHERE logical_name=%s FOR UPDATE", (logical_name,))
        if cursor.fetchone()["collection_name"] != expected:
            raise RuntimeError("活动集合已被另一次维护操作切换，请重新运行重建。")
        for doc_id, name, path, file_type, pages, chunks in records:
            cursor.execute(
                "SELECT doc_id, file_name, status FROM documents WHERE doc_id=%s OR file_name=%s FOR UPDATE",
                (doc_id, name),
            )
            previous = cursor.fetchall()
            if not previous:
                cursor.execute(
                    """INSERT INTO documents
                           (doc_id,title,file_name,file_path,file_type,status,page_count,chunk_count)
                       VALUES (%s,%s,%s,%s,%s,'READY',%s,%s)""",
                    (doc_id, Path(name).stem, name, path, file_type, pages, chunks),
                )
            elif len(previous) != 1 or previous[0]["doc_id"] != doc_id or previous[0]["file_name"] != name:
                raise RuntimeError(f"MySQL 资料编号冲突：{name}")
            elif previous[0]["status"] == "READY":
                cursor.execute(
                    "UPDATE documents SET page_count=%s, chunk_count=%s WHERE doc_id=%s",
                    (pages, chunks, doc_id),
                )
        cursor.execute("UPDATE knowledge_base SET collection_name=%s WHERE logical_name=%s", (target, logical_name))
