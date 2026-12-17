"""Run against a freshly initialized isolated instance on the supplied URL."""
import sys
import uuid

import httpx

BASE = sys.argv[1]
with httpx.Client(base_url=BASE, timeout=60, trust_env=False) as api:
    def login(name, password):
        response = api.post("/api/auth/login", json={"username": name, "password": password})
        return {"Authorization": "Bearer " + response.raise_for_status().json()["data"]["token"]}

    admin = login("admin", "admin123")
    student = login("student", "123456")
    unique = uuid.uuid4().hex[:8]
    paragraph = "宿舍公约明确说明了安静时段，沟通会安排在星期三晚上八点。参与者可预先记录自己的作息和学习安排。"

    def data(method, url, headers=student, **kwargs):
        response = api.request(method, url, headers=headers, **kwargs).raise_for_status()
        body = response.json()
        assert body["code"] == 0, body
        return body["data"]

    def upload(name, text, root=None):
        return data("POST", "/api/admin/documents/upload", admin, files={"file": (name, text.encode())},
                    data={"version_of": root} if root else None)["doc_id"]

    def change(doc, action, topic=None):
        return data("PATCH", f"/api/admin/documents/{doc}", admin, json={"action": action, "topic": topic})

    def listing():
        return {item["doc_id"]: item for item in data("GET", "/api/documents")["items"]}

    def ask(doc=None, **kwargs):
        return data("POST", "/api/qa/ask", json={"question": "宿舍沟通会安静时段", "mode": "hybrid", "doc_id": doc, **kwargs})

    first = upload(f"rules-{unique}.md", paragraph)
    assert first in listing()
    change(first, "tag", "宿舍沟通")
    filtered = ask(topic="宿舍沟通", file_type="md")
    assert filtered["evidences"] and {ev["doc_id"] for ev in filtered["evidences"]} == {first}
    assert not ask(topic="不存在的标签")["evidences"]
    print("PASS | 主题和类型同时约束两路检索")

    old = ask(first)
    follow = ask(first, follow_up=True, session_id=old["session_id"])
    assert follow["session_id"] == old["session_id"]
    reference = {"turn_id": old["turn_id"], "evidence_no": 1}
    assert api.post("/api/favorites", headers=admin, json=reference).status_code == 404
    data("POST", "/api/favorites", json={"doc_id": first})
    data("POST", "/api/favorites", json=reference)
    data("POST", "/api/favorites", json=reference)
    saved = data("GET", "/api/favorites")
    assert len([item for item in saved if item["doc_id"] == first]) == 2
    assert not any(item["doc_id"] == first for item in data("GET", "/api/favorites", admin))
    print("PASS | 资料与证据收藏幂等、按用户隔离")

    feedback = data("POST", "/api/feedback", json={**reference, "message": "请核对会议时间"})["feedback_id"]
    url = f"/api/admin/feedback/{feedback}"
    assert api.patch(url, headers=student).status_code == 403
    data("PATCH", url, admin)
    assert next(item for item in data("GET", "/api/feedback") if item["feedback_id"] == feedback)["status"] == "resolved"
    print("PASS | 反馈提交、管理员处理及结果回读")

    second = upload(f"rules-{unique}-v2.md", paragraph.replace("星期三", "星期四"), root=first)
    assert first in listing() and second not in listing()
    assert api.get(f"/api/documents/{second}/file", headers=student).status_code == 404
    assert api.post("/api/qa/ask", headers=student, json={"question": "宿舍", "doc_id": second}).status_code == 404
    assert api.patch(f"/api/admin/documents/{second}", headers=student, json={"action": "publish"}).status_code == 403
    change(second, "publish")
    assert second in listing() and first not in listing()
    assert all(ev["doc_id"] != first for ev in ask()["evidences"])
    assert api.get(f"/api/documents/{first}/file", headers=student).content == paragraph.encode()
    assert ask(second)["evidences"]
    change(second, "archive")
    assert first not in listing() and second not in listing()
    change(first, "publish")
    assert first in listing() and second not in listing()
    print("PASS | 草稿隔离、发布切换、下架恢复、历史版本原件")

    session_url = f"/api/qa/history/{old['session_id']}"
    assert data("DELETE", session_url, admin)["deleted"] == 0
    assert data("DELETE", session_url)["deleted"] == 2
    assert data("GET", "/api/qa/history", params={"session_id": old["session_id"]})["items"] == []
    for item in saved:
        if item["doc_id"] == first:
            data("DELETE", f"/api/favorites/{first}", params={"chunk_id": item["chunk_id"]})
    assert not any(item["doc_id"] == first for item in data("GET", "/api/favorites"))
    print("PASS | 同一会话追问记录、删除会话与引用、取消收藏")
