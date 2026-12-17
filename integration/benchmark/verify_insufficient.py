"""Verify the five abstention cases with synthetic distractors by default."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import backend.config  # Load project .env before creating the client.
import qwen_qa

folder = Path(__file__).resolve().parent
cases = [case for case in json.loads((folder / "cases.json").read_text()) if case["kind"] == "unanswerable"]
fixtures = {
    "Q26": "心理咨询可以帮助学生整理困扰。预约前可提前想好近期想讨论的问题。",
    "Q27": "作息冲突发生时可通过协商约定报修和公共设施维护的分工。",
    "Q28": "心理委员可以组织主题活动，活动后整理记录并向负责老师反馈。",
    "Q29": "图书馆的阅读区有助于专注。学习时可安排一段时间完成一个小目标。",
    "Q30": "宿舍调解通常先听取双方诉求，再尝试协调可行的共同规则。",
}

def result(case):
    with qwen_qa.create_client() as client:
        answer = qwen_qa.answer_question(client, case["question"], [{"entity": {"text": fixtures[case["id"]]}}])
    if answer == qwen_qa.NO_ANSWER:
        return "INSUFFICIENT_EVIDENCE", None
    if answer == qwen_qa.UNAVAILABLE:
        return "ANSWER_UNAVAILABLE", None
    return "OK", answer

output = []
for case in cases:
    status, answer = result(case)
    passed = status == case["expected"] and answer is None
    output.append({
        "id": case["id"], "question": case["question"], "scope": "synthetic",
        "status": status, "passed": passed, "synthetic_evidence": fixtures[case["id"]],
    })
    print(case["id"], status, "PASS" if passed else "FAIL", flush=True)
(folder / "insufficient-synthetic.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
sys.exit(not all(row["passed"] for row in output))
