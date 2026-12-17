"""Run against an isolated backend with MySQL and Milvus Lite configured."""
import sys
import httpx

api = httpx.Client(base_url=sys.argv[1], timeout=40, trust_env=False)
def login(user, password):
    r = api.post("/api/auth/login", json={"username": user, "password": password})
    return {"Authorization": "Bearer " + r.json()["data"]["token"]}

admin = login("admin", "admin123")
student = login("student", "123456")
passage = "宿舍约定可以先安排固定的安静时段，再由同学共同协商调整。" * 4
files = {"file": ("http-accept.txt", passage.encode())}
assert api.post("/api/admin/documents/upload", headers=student, files=files).status_code == 403
doc = api.post("/api/admin/documents/upload", headers=admin, files=files).json()["data"]
assert doc["status"] == "READY" and doc["chunk_count"] == 1, doc
key = doc["doc_id"]
answer = api.post("/api/qa/ask", headers=student, json={
    "question": "宿舍安静时段", "mode": "hybrid", "doc_id": key}).json()["data"]
ev = answer["evidences"][0]
assert ev["doc_id"] == key and ev["excerpt"] == passage
assert api.get(f"/api/documents/{key}/file", headers=student).content == passage.encode()
rows = api.get("/api/qa/history", params={"session_id": answer["session_id"]}, headers=student).json()["data"]["items"]
assert rows[0]["evidences"] == answer["evidences"]
print("PASS | HTTP 上传 → MySQL 登记 → Milvus Lite 检索 → 原文 → MySQL 引用回读")
print(key, ev["chunk_id"], ev["ranks"])
