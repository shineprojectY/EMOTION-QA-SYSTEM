"""把本仓库的基线资料登记到 MySQL 台账。"""

from __future__ import annotations

import argparse

from .config import PROJECT_ROOT, transaction


# 与随仓库提供的首次建库文件排序一致，包含后端离线知识库桩中的 doc05 和 doc07。
DEMO_SOURCES = (
    "《实验心理学》杨治良.pdf",
    "《教育心理学》.pdf",
    "亲密关系第5版（美）罗兰·米勒.pdf",
    "从未来时间透视视角看如何通过目标减轻大学生的焦虑水平.pdf",
    "压力之下，择要事为之：图解指南.pdf",
    "发展心理学(林崇德).pdf",
    "大学生宿舍人际关系对心理健康的影响及干预策略.pdf",
    "心理学与生活.pdf",
    "改变心理学的40项研究.pdf",
)


def _milvus_documents() -> dict[str, tuple[str, int, int]]:
    import build_kb
    from hybrid_search import iter_rows
    from pymilvus import MilvusClient

    documents: dict[str, tuple[str, int, int]] = {}
    client = MilvusClient(uri=build_kb.URI)
    try:
        collection = build_kb.active_collection()
        client.load_collection(collection)
        rows = iter_rows(client, collection, None, ["doc_id", "source", "page"])
        for row in rows:
            doc_id, source = row["doc_id"], row["source"]
            previous_source, max_page, count = documents.get(doc_id, (source, 0, 0))
            if previous_source != source:
                raise ValueError(f"Milvus 资料编号 {doc_id} 对应多个源文件")
            documents[doc_id] = (source, max(max_page, int(row["page"] or 1)), count + 1)
    finally:
        client.close()
    if len(documents) != len({source for source, _, _ in documents.values()}):
        raise ValueError("Milvus 基线中存在同名但编号不同的源文件")
    return documents


def seed_documents(*, mock: bool = False) -> tuple[int, int]:
    documents = (
        {f"doc{index:02d}": (source, 0, 0) for index, source in enumerate(DEMO_SOURCES, 1)}
        if mock else _milvus_documents()
    )
    if not documents:
        raise ValueError("未找到已完成初建的资料")

    corpus = (PROJECT_ROOT / "corpus").resolve()
    records = []
    for doc_id, (source, page_count, chunk_count) in documents.items():
        path = (corpus / source).resolve()
        file_type = path.suffix.lower().lstrip(".")
        if path.parent != corpus or path.name != source or not path.is_file() or file_type not in {"pdf", "txt", "md"}:
            raise ValueError(f"corpus/ 下未找到基线资料 {source}")
        records.append((doc_id, path.stem, source, str(path), file_type, page_count, chunk_count))

    inserted = 0
    with transaction() as cursor:
        for record in records:
            added = cursor.execute(
                """INSERT INTO documents
                     (doc_id, title, file_name, file_path, file_type, status, page_count, chunk_count)
                   VALUES (%s, %s, %s, %s, %s, 'READY', %s, %s)
                   ON DUPLICATE KEY UPDATE doc_id = documents.doc_id""",
                record,
            )
            inserted += added
            if not added:
                doc_id, _, source, *_ = record
                cursor.execute(
                    "SELECT doc_id, file_name FROM documents WHERE doc_id = %s OR file_name = %s FOR UPDATE",
                    (doc_id, source),
                )
                existing = cursor.fetchall()
                if len(existing) != 1 or existing[0] != {"doc_id": doc_id, "file_name": source}:
                    raise ValueError(f"基线资料 {doc_id} 与台账中的编号或文件名冲突")
    return inserted, len(records) - inserted


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock", action="store_true", help="登记随仓库提供的离线演示资料")
    args = parser.parse_args()
    inserted, skipped = seed_documents(mock=args.mock)
    print(f"基线资料台账初始化完成，新增 {inserted} 条，已存在 {skipped} 条。")


if __name__ == "__main__":
    main()
