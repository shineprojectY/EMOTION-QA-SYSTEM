"""Run fixed Top-5 retrieval cases against the project's current default collection."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import build_kb
from hybrid_search import fuse, lexical_hits
from mysql_db.mysql_store import list_documents
from pymilvus import MilvusClient
from search_cli import run_search

folder = Path(__file__).resolve().parent
fixture = folder / "cases.json"
cases = json.loads(fixture.read_text(encoding="utf-8"))
assert len(cases) == 30
assert sum(case["kind"] == "answerable" for case in cases) == 25
assert all(case.get("gold") for case in cases if case["kind"] == "answerable")
docs = list_documents(only_ready=True)
docs.sort(key=lambda doc: doc["doc_id"])
expr = "doc_id in " + json.dumps([doc["doc_id"] for doc in docs])
collection = build_kb.active_collection()
metadata = {
    "collection": collection,
    "backend": build_kb.EMB_BACKEND,
    "dimension": build_kb.EMB_DIM,
    "model": build_kb.EMB_MODEL,
    "local_model": __import__("os").environ.get("LOCAL_EMB_MODEL"),
    "cases_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
    "documents": [{"doc_id": doc["doc_id"], "source": doc["file_name"], "chunks": doc["chunk_count"]} for doc in docs],
}
client = MilvusClient(uri=build_kb.URI)
rows = []
try:
    client.load_collection(collection)
    metadata["collection_rows"] = int(client.get_collection_stats(collection)["row_count"])
    for case in cases:
        question = case["question"]
        dense, _ = run_search(client, question, k=50, expr=expr, mode="dense", collection=collection)
        bm25 = lexical_hits(client, collection, question, expr, 50)
        modes = {"dense": dense[:5], "bm25": bm25[:5], "hybrid": fuse(dense, bm25, 5)}
        gold = {piece["chunk_id"] for piece in case.get("gold", [])}
        row = {"id": case["id"], "question": question, "kind": case["kind"], "modes": {}}
        for mode, hits in modes.items():
            candidates = [{key: hit["entity"][key] for key in ("chunk_id", "source", "page")} for hit in hits]
            rank = next((i for i, hit in enumerate(candidates, 1) if hit["chunk_id"] in gold), None)
            row["modes"][mode] = {"candidates": candidates, "first_gold_rank": rank}
        rows.append(row)
        print(case["id"], " ".join(f"{mode}={data['first_gold_rank'] or '-'}" for mode, data in row["modes"].items()), flush=True)
finally:
    client.close()

metrics = {}
for mode in ("dense", "bm25", "hybrid"):
    ranks = [row["modes"][mode]["first_gold_rank"] for row in rows if row["kind"] == "answerable"]
    metrics[mode] = {
        "hit_at_5": sum(rank is not None for rank in ranks),
        "total": len(ranks),
        "mrr_at_5": sum(1 / rank for rank in ranks if rank is not None) / len(ranks),
    }
report = {"metadata": metadata, "metrics": metrics, "cases": rows}
(folder / "retrieval-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(metrics, ensure_ascii=False))
