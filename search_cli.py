# -*- coding: utf-8 -*-
"""检索演示：问题 → 向量 → 在 Milvus 里按相似度取片段。

用法：
  python search_cli.py stats
  python search_cli.py search "和室友聊不到一块儿，我能做些什么"
  python search_cli.py search "宿舍矛盾" --doc doc03 --k 5
  python search_cli.py sweep "宿舍矛盾"
"""
import argparse
import time

from dotenv import load_dotenv
from pymilvus import MilvusClient

from hybrid_search import fuse, lexical_hits
from build_kb import URI, active_collection, embed

load_dotenv()


def client():
    return MilvusClient(uri=URI)


def show_stats(cli):
    collection = active_collection()
    if not cli.has_collection(collection):
        print(f"[!] 集合 {collection} 不存在，先跑 build_kb.py")
        return
    stats = cli.get_collection_stats(collection)
    print(f"集合：{collection}")
    print(f"实体数：{stats.get('row_count')}")
    for name in cli.list_indexes(collection):
        info = cli.describe_index(collection, name)
        print(f"索引：{name}  类型={info.get('index_type')}  度量={info.get('metric_type')}")
    print(f"URI：{URI}")


def run_search(cli, query, k=5, ef=64, expr=None, mode="dense", *, details=None, collection=None):
    if not 1 <= k <= 16384:
        raise ValueError("k 应在 1 至 16384 之间")
    limit = max(50, k) if mode == "hybrid" else k
    t0 = time.perf_counter()
    collection = collection or active_collection()
    cli.load_collection(collection)
    dense_error = None
    try:
        vec = embed([query])[0]
        dense = cli.search(
            collection_name=collection,
            data=[vec],
            limit=limit,
            filter=expr or "",
            consistency_level="Strong",
            output_fields=["chunk_id", "text", "source", "page", "doc_id"],
            search_params={"metric_type": "COSINE", "params": {"ef": max(ef, limit)}},
        )[0]
    except (Exception, SystemExit) as exc:
        if mode != "hybrid" or details is None:
            raise
        dense_error = exc
        dense = []
    hits = dense
    if mode == "hybrid":
        try:
            lexical = lexical_hits(cli, collection, query, expr, limit)
        except Exception:
            if dense_error or details is None:
                raise
            lexical = []
            details["notice"] = "关键词检索暂不可用，已使用向量检索。"
        if dense_error:
            details["notice"] = "向量检索暂不可用，已使用关键词检索。"
        hits = fuse(dense, lexical, k)
    return hits, (time.perf_counter() - t0) * 1000


def show_hits(hits, cost):
    print(f"\n命中 {len(hits)} 条，检索耗时 {cost:.1f} ms\n")
    for i, h in enumerate(hits, 1):
        e = h["entity"]
        snippet = e["text"].replace("\n", " ")[:60]
        label = "RRF " + str(h["ranks"]) if "ranks" in h else "COSINE"
        print(f"[{i}] {label} {h['distance']:.4f} | {e['doc_id']} | {e['source']} 第 {e['page']} 页")
        print(f"    {snippet}…")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("stats")

    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("--mode", choices=["hybrid","dense"], default="hybrid")
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--ef", type=int, default=64)
    p.add_argument("--doc", default=None, help="只看某一份文档，例如 --doc doc03")
    p.add_argument("--filter", default=None, help="自定义过滤表达式")

    s = sub.add_parser("sweep")
    s.add_argument("query")
    s.add_argument("--k", type=int, default=5)

    args = ap.parse_args()
    cli = client()

    if args.cmd == "stats":
        show_stats(cli)
        return

    if args.cmd == "search":
        expr = args.filter
        if not expr and args.doc:
            expr = f'doc_id == "{args.doc}"'
        hits, cost = run_search(cli, args.query, args.k, args.ef, expr, args.mode)
        show_hits(hits, cost)
        return

    print(f"问题：{args.query}\n")
    print(f"{'ef':>6} {'耗时(ms)':>10}  {'首条相似度':>10}")
    for ef in (16, 64, 256):
        runs = []
        for _ in range(3):
            hits, cost = run_search(cli, args.query, args.k, ef)
            runs.append((cost, hits[0]["distance"] if hits else 0))
        costs = sorted(x[0] for x in runs)
        print(f"{ef:>6} {costs[1]:>10.1f}  {runs[0][1]:>10.4f}")


if __name__ == "__main__":
    main()
