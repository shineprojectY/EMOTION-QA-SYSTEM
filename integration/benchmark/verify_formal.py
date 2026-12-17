"""Verify official-library abstention through the normal student HTTP route."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fastapi.testclient import TestClient
from backend.main import app
from backend.kb_bridge import requires_campus_record

folder = Path(__file__).resolve().parent
cases = [case for case in json.loads((folder / "cases.json").read_text()) if case["kind"] == "unanswerable"]
controls = (
    "如何准备第一次心理咨询预约？",
    "学校一般如何培训心理委员？",
    "压力指南为什么建议观察几样东西？",
    "从众研究里有多少人参考多数意见？",
)
assert all(not requires_campus_record(question) for question in controls)
assert requires_campus_record("今晚预约还剩多少个名额？")
records = []
with TestClient(app) as api:
    auth = api.post("/api/auth/login", json={"username": "student", "password": "123456"}).raise_for_status().json()["data"]
    headers = {"Authorization": "Bearer " + auth["token"]}
    for row in cases:
        # If the local decision regresses, the test stops before sending project excerpts.
        with patch("qwen_qa.get_service_client", side_effect=AssertionError("unexpected cloud call")):
            body = api.post("/api/qa/ask", headers=headers, json={
                "question": row["question"], "mode": "qa", "top_k": 5,
            }).raise_for_status().json()["data"]
        ok = body["status"] == row["expected"] and body["answer"] is None
        assert ok and body["evidences"] and body["timing_ms"]["generation_ms"] == 0, row["id"]
        history = api.get("/api/qa/history", headers=headers, params={"session_id": body["session_id"]}).raise_for_status().json()["data"]["items"]
        assert history[0]["status"] == body["status"] and history[0]["evidences"] == body["evidences"]
        records.append({
            "id": row["id"], "status": body["status"], "passed": ok, "notice": body["notice"],
            "candidate_ids": [item["chunk_id"] for item in body["evidences"]],
            "generation_ms": body["timing_ms"]["generation_ms"], "cloud_called": False,
        })
        print("PASS", row["id"], body["status"], len(body["evidences"]), flush=True)
(folder / "insufficient-formal.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
