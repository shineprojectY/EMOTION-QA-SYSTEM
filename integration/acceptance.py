"""Run from the repository root with python integration/acceptance.py."""
import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["BACKEND_MOCK_KB"] = "1"
from backend import main

from backend import mysql_store as memory_store

# This suite runs offline. http_chain.py covers the default MySQL adapter.
main.mysql_store = memory_store
client = TestClient(main.app)
failures = []


def check(label, condition, actual):
    print(f"{'PASS' if condition else 'FAIL'} | {label} | {actual}")
    if not condition:
        failures.append(label)


def login(name, password):
    data = client.post("/api/auth/login", json={"username": name, "password": password}).json()["data"]
    check(f"{name} 登录", data["user"]["role"] == name, data["user"]["role"])
    return {"Authorization": "Bearer " + data["token"]}


def run(directory):
    main.CORPUS_DIR = Path(directory)
    student = login("student", "123456")
    admin = login("admin", "admin123")
    upload = "/api/admin/documents/upload"
    passage = "宿舍沟通先约定安静时段，再轮流表达需求。"
    files = {"file": ("acceptance.txt", passage.encode())}
    for name, headers, expected in [("未登录上传", {}, 401), ("学生上传", student, 403)]:
        response = client.post(upload, headers=headers, files=files)
        check(name, response.status_code == expected, response.status_code)
    doc = client.post(upload, headers=admin, files=files).json()["data"]
    key = doc["doc_id"]
    check("管理员导入", doc["status"] == "READY" and doc["chunk_count"] == 1, doc["status"])
    docs = client.get("/api/documents", headers=student).json()["data"]["items"]
    check("学生资料列表", any(d["doc_id"] == key for d in docs), key)
    again = client.post(upload, headers=admin, files=files).json()["data"]
    check("重复上传", again["doc_id"] == key and again["chunk_count"] == 1, again["chunk_count"])
    bad = client.post(upload, headers=admin, files={"file": ("acceptance.txt", b"other")})
    check("同名异文", bad.status_code == 409, bad.status_code)

    def ask(q, mode="qa", doc_id=key):
        return client.post("/api/qa/ask", headers=student, json={
            "question": q, "mode": mode, "doc_id": doc_id, "top_k": 3}).json()["data"]

    for mode in ("dense", "hybrid", "qa"):
        answer = ask("宿舍沟通如何表达需求？", mode)
        hits = answer["evidences"]
        check(mode + " 命中新资料", answer["status"] == "OK" and len(hits) == 1
              and hits[0]["doc_id"] == key and hits[0]["excerpt"] == passage, answer["status"])
    evidence = hits[0]
    raw = client.get(f"/api/documents/{evidence['doc_id']}/file", headers=student)
    check("引用回查 TXT", "[1]" in answer["answer"] and evidence["page"] is None
          and raw.content == passage.encode(), raw.status_code)
    history = "/api/qa/history?session_id=" + answer["session_id"]
    rows = client.get(history, headers=student).json()["data"]["items"]
    check("历史引用快照", len(rows) == 1 and rows[0]["turn_id"] == answer["turn_id"]
          and rows[0]["evidences"] == hits, len(rows))
    count = client.get(history, headers=admin).json()["data"]["total"]
    check("历史按用户隔离", count == 0, count)
    for question in ("XYZ987654", "宿舍沟通咨询今天还有几个预约余号？"):
        result = ask(question)
        check(question, result["status"] == "INSUFFICIENT_EVIDENCE" and not result["answer"],
              result["status"])
    result = ask("宿舍沟通模拟超时")
    check("生成故障保留证据", result["status"] == "ANSWER_UNAVAILABLE" and result["evidences"],
          result["status"])
    failed = client.post(upload, headers=admin, files={"file": ("blank.txt", b" ")}).json()["data"]
    visible = client.get("/api/documents", headers=student).json()["data"]["items"]
    check("失败资料对学生隐藏", failed["status"] == "FAILED" and failed["error_msg"]
          and all(d["doc_id"] != failed["doc_id"] for d in visible), failed["status"])
    Path(directory, "blank.txt").write_text(passage, encoding="utf-8")
    retried = client.post(f"/api/admin/documents/{failed['doc_id']}/retry", headers=admin).json()["data"]
    check("修复文件后重试", retried["status"] == "READY" and retried["doc_id"] == failed["doc_id"],
          retried["status"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(temp)
    sys.exit(bool(failures))
