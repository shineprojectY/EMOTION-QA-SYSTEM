"""Exercise managed rebuild with a fresh, explicitly named test catalog."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_kb
import pymupdf
from backend import main
from fastapi.testclient import TestClient
from mysql_db import mysql_store
from mysql_db import seed_documents
from pymilvus import MilvusClient

assert os.environ["MYSQL_DB"].startswith("e_rebuild_")
assert build_kb.COLLECTION.startswith("kb_rebuild_test_")
assert build_kb.EMB_BACKEND == "hash"
client = MilvusClient(uri=build_kb.URI)
assert not client.has_collection(build_kb.COLLECTION), "use a new test collection"
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    corpus = root / "corpus"
    corpus.mkdir()
    build_kb.CORPUS = corpus
    main.CORPUS_DIR = corpus
    main.kb_bridge.REPO_ROOT = root
    seed_documents.PROJECT_ROOT = root
    phrase = "The scheduled dormitory discussion allows every student to arrange quiet time and explain their needs."
    (corpus / "z-seed.txt").write_text(phrase, encoding="utf-8")
    build_kb.build()
    assert seed_documents.seed_documents() == (1, 0)
    with pymupdf.open() as pdf:
        for text in (phrase, "The short second page"):
            pdf.new_page().insert_text((40, 40), text)
        original = pdf.tobytes()
    api = TestClient(main.app)

    def login(user, password):
        reply = api.post("/api/auth/login", json={"username": user, "password": password})
        return {"Authorization": "Bearer " + reply.raise_for_status().json()["data"]["token"]}

    admin = login("admin", "admin123")
    student = login("student", "123456")
    current_chunk_text = build_kb.chunk_text

    def old_chunk_text(text):
        return [span for span in current_chunk_text(text) if len(span[2]) >= 60]

    with patch.object(build_kb, "chunk_text", old_chunk_text):
        upload = api.post("/api/admin/documents/upload", headers=admin,
                          files={"file": ("a-version.pdf", original, "application/pdf")}).raise_for_status().json()
    assert upload["code"] == 0 and upload["data"]["chunk_count"] == 1
    document = upload["data"]["doc_id"]
    assert document.startswith("add_")
    before = api.post("/api/qa/ask", headers=student, json={
        "question": "dormitory discussion", "mode": "hybrid", "doc_id": document
    }).raise_for_status().json()["data"]
    old = build_kb.active_collection()
    with patch.object(build_kb, "embed", side_effect=RuntimeError("injected embedding error")):
        try:
            build_kb.build(rebuild=True)
        except RuntimeError as exc:
            assert "injected embedding error" in str(exc)
        else:
            raise AssertionError("Rebuild tolerated missing embeddings")
    assert build_kb.active_collection() == old
    assert mysql_store.get_document(document)["chunk_count"] == 1
    print("PASS | 重建向量化失败时旧集合和 MySQL 台账继续生效")

    build_kb.build(rebuild=True)
    active = build_kb.active_collection()
    assert active != old and client.has_collection(old)
    assert int(client.get_collection_stats(active)["row_count"]) == 3
    assert mysql_store.get_document(document)["chunk_count"] == 2
    assert mysql_store.get_document("doc01")["file_name"] == "z-seed.txt"
    history = api.get("/api/qa/history", headers=student, params={"session_id": before["session_id"]}).json()["data"]["items"]
    assert history[0]["evidences"] == before["evidences"]
    assert api.get("/api/documents/" + document + "/file", headers=student).content == original
    result = api.post("/api/qa/ask", headers=student, json={
        "question": "short second page", "mode": "hybrid", "doc_id": document
    }).raise_for_status().json()["data"]
    assert any(hit["page"] == 2 for hit in result["evidences"])
    print("PASS | 新集合生效，原集合保留，资料编号、历史引用和 MySQL 计数一致")
client.close()
