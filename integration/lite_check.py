"""Use a fresh local Milvus Lite database and deterministic hash embeddings."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    os.environ.update(BACKEND_MOCK_KB="0", MILVUS_ENDPOINT=str(root / "test.db"), EMB_BACKEND="hash")
    import build_kb
    from backend import kb_bridge

    build_kb.CORPUS = root
    kb_bridge.REPO_ROOT = root
    (root / "seed.txt").write_text("轮流表达需求可以帮助沟通。" * 8, encoding="utf8")
    build_kb.build()
    source = root / "new.txt"
    source.write_text("晚自习结束后先商定宿舍的安静时段。" * 6, encoding="utf8")
    first = kb_bridge.ingest_or_retry_file(source, "new")
    again = kb_bridge.ingest_or_retry_file(source, "new")
    assert first == again and first["chunk_count"] == 1
    print("PASS | 增量导入与重复导入 |", first)
    for mode in ("dense", "hybrid", "qa"):
        result = kb_bridge.query_and_answer("宿舍的安静时段", first["doc_id"], mode, 3)
        assert result["evidences"][0]["excerpt"] == source.read_text(encoding="utf8")
        assert result["status"] == ("ANSWER_UNAVAILABLE" if mode == "qa" else "OK")
        print("PASS |", mode, "|", result["status"])
