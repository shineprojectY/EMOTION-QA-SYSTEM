# -*- coding: utf-8 -*-
"""交互式提问：回车一句，看数据库返回什么。演示时用这个最顺。

用法：
  python ask.py              # 进入提问模式，输入 exit 退出
  python ask.py --doc doc03  # 只在这一份文档里问
"""
import argparse
import json

from pymilvus import MilvusClient

from build_kb import URI, EMB_BACKEND, active_collection
from search_cli import run_search

ap = argparse.ArgumentParser()
ap.add_argument("--doc", default=None, help="限定某一份文档，例如 doc03")
ap.add_argument("--k", type=int, default=3)
ap.add_argument("--mode", choices=["hybrid","dense"], default="hybrid")
ap.add_argument("--qwen", action="store_true", help="用检索片段生成带引用的千问回答")
args = ap.parse_args()

qwen_client = None
if args.qwen:
    from qwen_qa import answer_question, create_client

    if EMB_BACKEND == "hash":
        ap.error("--qwen 需要使用真实向量建库和查询")
    try:
        qwen_client = create_client()
    except ValueError as error:
        ap.error(str(error))

expr = f"doc_id == {json.dumps(args.doc, ensure_ascii=False)}" if args.doc else None
cli = MilvusClient(uri=URI)

print(f"集合 {active_collection()} @ {URI}")
if EMB_BACKEND == "hash":
    print("[注意] 当前是假向量（EMB_BACKEND=hash），结果只证明链路通，没有语义意义。\n")
else:
    print("输入问题回车即可，输入 exit 退出。\n")

while True:
    try:
        q = input("问：").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not q or q.lower() in ("exit", "quit", "q"):
        break
    hits, cost = run_search(cli, q, args.k, 64, expr, args.mode)
    if qwen_client is not None:
        print(f"答：{answer_question(qwen_client, q, hits)}")
    elif not hits:
        print("答：证据不足，无法回答（当前范围未检索到资料片段）。")
    print(f"检索：命中 {len(hits)} 条，{cost:.1f} ms")
    for i, h in enumerate(hits, 1):
        e = h["entity"]
        label = "RRF " + str(h["ranks"]) if "ranks" in h else "COSINE"
        print(f"  [{i}] {label} {h['distance']:.4f}  {e['source']}  第 {e['page']} 页")
        print(f"      {e['text'][:80].replace(chr(10), ' ')}…")
    print()

print("再见。")
