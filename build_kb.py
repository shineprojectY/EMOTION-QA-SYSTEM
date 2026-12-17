# -*- coding: utf-8 -*-
"""把 corpus/ 下的 PDF / TXT 变成 Milvus 里的知识块。

演示重点：切块 → 向量化 → 建 collection → 建索引 → 写入 → 核对数量。
运行：
  python build_kb.py --dry-run          # 只切块、不连库，先看规模
  python build_kb.py --rebuild          # 真正建库
"""
import argparse
import hashlib
import json
from filelock import FileLock
import os
import re
import time
import uuid
from bisect import bisect_right
from collections import Counter
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from pymilvus import DataType, MilvusClient

load_dotenv()

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
URI = os.getenv("MILVUS_ENDPOINT", "http://localhost:19530")
COLLECTION = os.getenv("COLLECTION", "kb_chunks")
EMB_BACKEND = os.getenv("EMB_BACKEND", "siliconflow")
EMB_MODEL = os.getenv("EMB_MODEL", "BAAI/bge-m3")
EMB_DIM = int(os.getenv("EMB_DIM", "1024"))
CHUNK_SIZE = 500
OVERLAP = 60


def active_collection():
    # Lite databases are independent of the persistent Web catalog.
    if URI.endswith(".db") or not os.getenv("MYSQL_PASSWORD"):
        return COLLECTION
    from mysql_db.knowledge_base import current_collection

    return current_collection(COLLECTION)


# ---------------------------------------------------------------- 读文件
def read_doc(path: Path):
    """返回 [(页码, 文本)]"""
    if path.suffix.lower() in (".txt", ".md"):
        return [(1, path.read_text(encoding="utf-8", errors="ignore"))]

    import pymupdf

    with pymupdf.open(path) as doc:
        pages = [(i, page.get_text("text")) for i, page in enumerate(doc, start=1)]
    if any(not text.strip() for _, text in pages):
        with path.open("rb") as original:
            checksum = hashlib.file_digest(original, "sha256").hexdigest()
        cache = ROOT / "volumes" / "ocr" / f"{checksum}.json"
        if cache.is_file():
            records = json.loads(cache.read_text(encoding="utf-8"))
            scanned = {record["page"]: record["text"] for record in records}
            pages = [(number, text if text.strip() else scanned.get(number, ""))
                     for number, text in pages]
    return pages


def clean_pages(pages, drop_repeat_ratio=0.3):
    """去掉页眉页脚这类在多数页重复出现的短行，并压缩空白。"""
    if len(pages) >= 4:
        counts = Counter()
        for _, t in pages:
            for line in {l.strip() for l in t.splitlines() if 0 < len(l.strip()) < 30}:
                counts[line] += 1
        limit = max(2, int(len(pages) * drop_repeat_ratio))
        repeated = {k for k, v in counts.items() if v >= limit}
    else:
        repeated = set()

    out = []
    for page_no, text in pages:
        lines = []
        for line in text.splitlines():
            s = line.strip().replace("\u3000", " ")
            if not s or s in repeated or len(s) <= 2:
                continue
            s = re.sub(r"[ \t]{2,}", " ", s)
            lines.append(s)
        out.append((page_no, "\n".join(lines)))
    return out


def chunk_text(text, size=CHUNK_SIZE, overlap=OVERLAP):
    """按句末标点优先切，返回 [(start, end, 块文本)]"""
    spans, start, L = [], 0, len(text)
    while start < L:
        end = min(start + size, L)
        if end < L:
            w = text[start:end]
            cut = max(w.rfind("。"), w.rfind("！"), w.rfind("？"), w.rfind("\n"))
            if cut > size * 0.5:
                end = start + cut + 1
        piece = text[start:end].strip()
        if len(piece) >= 60 or (start == 0 and end == L and piece):
            spans.append((start, end, piece))
        if end >= L:
            break
        start = max(end - overlap, start + 1)
    return spans


def chunk_doc(pages):
    """逐页切；文字稀疏的图文手册按全文合并后再切，并把块映射回页码。"""
    total = sum(len(t) for _, t in pages)
    sparse = len(pages) >= 10 and total / max(len(pages), 1) < 400
    rows = []

    if sparse:
        merged = "\n".join(t for _, t in pages)
        offsets, acc = [], 0
        for page_no, t in pages:
            offsets.append(acc)
            acc += len(t) + 1
        for seq, (start, _, piece) in enumerate(chunk_text(merged)):
            idx = bisect_right(offsets, start) - 1
            rows.append((pages[max(idx, 0)][0], seq, piece))
        return rows, True

    for page_no, text in pages:
        for seq, (_, _, piece) in enumerate(chunk_text(text)):
            rows.append((page_no, seq, piece))
    return rows, False


# ---------------------------------------------------------------- 向量化
def embed(texts):
    if EMB_BACKEND == "hash":
        out = []
        for t in texts:
            seed = int(hashlib.md5(t.encode()).hexdigest()[:8], 16)
            v = np.random.default_rng(seed).normal(size=EMB_DIM)
            out.append((v / np.linalg.norm(v)).tolist())
        return out

    if EMB_BACKEND == "local":
        from sentence_transformers import SentenceTransformer

        global _local_model
        try:
            _local_model
        except NameError:
            _local_model = SentenceTransformer(os.getenv("LOCAL_EMB_MODEL", "BAAI/bge-small-zh-v1.5"))
        vecs = _local_model.encode(texts, normalize_embeddings=True, batch_size=32)
        return [v.tolist() for v in vecs]

    key = os.getenv("SILICONFLOW_API_KEY", "").strip()
    if not key:
        raise SystemExit("未配置 SILICONFLOW_API_KEY。请在 .env 里填写，或先把 EMB_BACKEND 改成 hash 跑通链路。")
    from openai import OpenAI

    cli = OpenAI(api_key=key,
                 base_url=os.getenv("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1"))
    resp = cli.embeddings.create(model=EMB_MODEL, input=texts)
    return [d.embedding for d in resp.data]


# ---------------------------------------------------------------- 建库
def appended_doc_id(filename):
    return "add_" + hashlib.sha256(filename.encode()).hexdigest()[:32]


def collect_rows(document_ids=None):
    files = [p for p in sorted(CORPUS.iterdir()) if p.suffix.lower() in (".pdf", ".txt", ".md")]
    if not files:
        raise SystemExit(f"请把语料放进 {CORPUS}")

    rows, report = [], []
    for no, path in enumerate(files, start=1):
        raw_pages = read_doc(path)
        if path.suffix.lower() == ".pdf":
            missing = [number for number, text in raw_pages if not text.strip()]
            if missing:
                print(f"[提示] {path.name} 无正文页数 {len(missing)}，前 10 页码：{missing[:10]}")
        pages = clean_pages(raw_pages)
        chunks, merged = chunk_doc(pages)
        if document_ids is None:
            doc_id = f"doc{no:02d}"
        else:
            doc_id = document_ids.get(path.name) or appended_doc_id(path.name)
        for page_no, seq, piece in chunks:
            rows.append({
                "chunk_id": f"{doc_id}_p{page_no:03d}_{seq:02d}",
                "doc_id": doc_id,
                "source": path.name,
                "page": page_no,
                "text": piece[:4000],
            })
        report.append((path.name, len(pages), len(chunks), merged))
    return rows, report


def build(rebuild=False, dry_run=False):
    if dry_run:
        rows, report = collect_rows()
        print_report(rows, report)
        print("\n[--dry-run] 只切块，不连库。")
        return
    if rebuild:
        rebuild_managed()
        return
    client = MilvusClient(uri=URI)
    try:
        collection = active_collection()
        if client.has_collection(collection):
            print(f"[!] 集合 {collection} 已存在，加 --rebuild 重建")
            return
        rows, report = collect_rows()
        print_report(rows, report)
        write_collection(client, collection, rows)
    finally:
        client.close()


def print_report(rows, report):
    print(f"{'文档':<44}{'页数':>6}{'块数':>6}  切法")
    for name, pages_n, chunks_n, merged in report:
        print(f"{name[:42]:<44}{pages_n:>6}{chunks_n:>6}  {'合并后切' if merged else '逐页切'}")
    print(f"{'合计':<44}{sum(r[1] for r in report):>6}{len(rows):>6}")


def rebuild_managed():
    """Keep the live collection and publish a verified replacement through MySQL."""
    from hybrid_search import iter_rows
    from mysql_db.knowledge_base import publish_collection
    from mysql_db.mysql_store import list_documents

    if URI.endswith(".db") or not os.getenv("MYSQL_PASSWORD"):
        raise SystemExit("安全切换重建需要独立 Milvus 服务和 MySQL 台账。首次建库请直接运行 build_kb.py。")

    current = active_collection()
    client = MilvusClient(uri=URI)
    try:
        if not client.has_collection(current):
            raise RuntimeError("活动集合不存在，请先初建并同步 MySQL 台账。")

        registered = {doc["file_name"]: doc for doc in list_documents()}
        document_ids = {name: doc["doc_id"] for name, doc in registered.items()}
        client.load_collection(current)
        existing = {}
        for row in iter_rows(client, current, None, ["chunk_id", "doc_id", "source", "page", "text"]):
            source = row["source"]
            if document_ids.setdefault(source, row["doc_id"]) != row["doc_id"]:
                raise RuntimeError(f"{source} 的 Milvus 与 MySQL 资料编号不同，停止重建。")
            existing[row["chunk_id"]] = row

        rows, report = collect_rows(document_ids)
        print_report(rows, report)
        proposed = {row["chunk_id"]: row for row in rows}
        if len(proposed) != len(rows):
            raise RuntimeError("重建数据包含重复片段编号。")
        for chunk_id, old in existing.items():
            if proposed.get(chunk_id) != old:
                raise RuntimeError(f"片段 {chunk_id} 已变化或源文件缺失，请通过新版本流程处理。")
        counts = Counter(row["source"] for row in rows)
        for name, doc in registered.items():
            if doc["status"] == "PROCESSING":
                raise RuntimeError(f"{name} 正在导入或等待重试，请完成后再重建。")
            if doc["status"] == "READY" and not counts[name]:
                raise RuntimeError(f"已登记的资料 {name} 没有可重建的片段。")

        records = [
            (document_ids.get(name) or appended_doc_id(name), name, str((CORPUS / name).resolve()),
             Path(name).suffix.lower().lstrip("."), pages, counts[name])
            for name, pages, _, _ in report if counts[name]
        ]
        staging = f"{COLLECTION[:190]}_r_{uuid.uuid4().hex[:12]}"
        write_collection(client, staging, rows)
        client.load_collection(staging)
        actual = {row["chunk_id"]: row for row in
                  iter_rows(client, staging, None, ["chunk_id", "doc_id", "source", "page", "text"])}
        verification = {key: {field: value for field, value in row.items() if field != "dense"}
                        for key, row in proposed.items()}
        if actual != verification:
            raise RuntimeError("候选集合回读结果与预期不一致，原集合继续提供服务。")
        publish_collection(COLLECTION, current, staging, records)
        print(f"[OK] 已发布 {staging} 并同步 MySQL，保留原集合 {current}")
    finally:
        client.close()


def write_collection(client, collection, rows):
    if not rows:
        raise SystemExit("语料中没有可导入的文本块，请检查正文及长度。")
    lite = URI.endswith(".db")
    index_type = "AUTOINDEX" if lite else "HNSW"
    index_params = {} if lite else {"M": 16, "efConstruction": 200}

    t0 = time.time()
    print(f"[*] 向量化 {len(rows)} 块（后端 {EMB_BACKEND}）…")
    t1 = time.time()
    for i in range(0, len(rows), 32):
        batch = rows[i:i + 32]
        vecs = embed([r["text"] for r in batch])
        if len(vecs) != len(batch) or any(len(v) != EMB_DIM or not np.isfinite(v).all() for v in vecs):
            raise ValueError("向量数量、维度或数值不合法。")
        for r, v in zip(batch, vecs):
            r["dense"] = v
        print(f"\r    {min(i + 32, len(rows))}/{len(rows)}", end="", flush=True)
    print(f"\n[*] 向量化 {time.time() - t1:.1f}s，维度 {len(rows[0]['dense'])}")

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=128)
    schema.add_field("doc_id", DataType.VARCHAR, max_length=64)
    schema.add_field("source", DataType.VARCHAR, max_length=256)
    schema.add_field("page", DataType.INT32)
    schema.add_field("text", DataType.VARCHAR, max_length=4096)
    schema.add_field("dense", DataType.FLOAT_VECTOR, dim=EMB_DIM)

    idx = client.prepare_index_params()
    idx.add_index(field_name="dense", index_type=index_type,
                  metric_type="COSINE", params=index_params)
    client.create_collection(collection_name=collection, schema=schema, index_params=idx)
    print(f"[+] 集合已建：{collection}（索引 {index_type} / COSINE）")

    t2 = time.time()
    for i in range(0, len(rows), 200):
        client.insert(collection, rows[i:i + 200])
    client.flush(collection)
    print(f"[*] 写入 {time.time() - t2:.1f}s")

    stats = client.get_collection_stats(collection)
    if int(stats["row_count"]) != len(rows):
        raise RuntimeError("写入后实体数量与预期不一致。")
    print(f"[OK] 实体数 {stats['row_count']}（应等于 {len(rows)}）｜总耗时 {time.time() - t0:.1f}s")



def append_docs(paths):
    from hybrid_search import iter_rows
    client = MilvusClient(uri=URI)
    try:
        collection = active_collection()
        return _append_files(client, collection, paths, iter_rows)
    finally:
        client.close()


def _append_files(client, collection, paths, iter_rows):
    if not client.has_collection(collection):
        raise SystemExit("首次建库请运行 python build_kb.py")
    client.load_collection(collection)
    files = [Path(p) for p in paths] if paths else sorted(CORPUS.iterdir())
    for path in files:
        if not path.is_file() or path.suffix.lower() not in (".pdf", ".txt", ".md"):
            if paths:
                raise SystemExit(f"不支持的资料：{path.name}")
            continue
        chunks, _ = chunk_doc(clean_pages(read_doc(path)))
        if not chunks:
            raise SystemExit(f"{path.name} 没有可导入片段")
        expr = "source == " + json.dumps(path.name, ensure_ascii=False)
        old = list(iter_rows(client, collection, expr, ["chunk_id","doc_id","page","text"]))
        ids = {r["doc_id"] for r in old}
        if len(ids) > 1:
            raise SystemExit("同名资料对应多个文档，停止追加")
        doc_id = next(iter(ids), appended_doc_id(path.name))
        rows = {}
        for page, seq, text in chunks:
            key = f"{doc_id}_p{page:03d}_{seq:02d}"
            rows[key] = dict(chunk_id=key, doc_id=doc_id, source=path.name, page=page, text=text)
        for r in old:
            match = rows.get(r["chunk_id"])
            if not match or match["text"] != r["text"] or match["page"] != r["page"]:
                raise SystemExit(f"{path.name} 与库中同名资料不同，已停止")
        if old and not doc_id.startswith("add_") and len(old) != len(rows):
            raise SystemExit("旧资料块数发生变化，已停止")
        for r in old:
            rows.pop(r["chunk_id"])
        pending = list(rows.values())
        if not pending:
            print(f"[跳过] {path.name} 已存在")
            continue
        sample = client.query(collection_name=collection, filter="", limit=1,
                              output_fields=["text","dense"], consistency_level="Strong")
        if sample:
            a = np.asarray(sample[0]["dense"])
            b = np.asarray(embed([sample[0]["text"]])[0])
            if a.shape != b.shape or not np.dot(a,b) / (np.linalg.norm(a)*np.linalg.norm(b)) >= 0.99:
                raise SystemExit("编码模型与已有向量抽样不匹配，已停止")
        for start in range(0,len(pending),32):
            batch = pending[start:start+32]
            vectors = embed([r["text"] for r in batch])
            if len(vectors) != len(batch) or any(len(v) != EMB_DIM or not np.isfinite(v).all() for v in vectors):
                raise SystemExit("向量响应不完整，可修复后重试")
            for r,v in zip(batch,vectors):
                r["dense"] = v
            client.upsert(collection_name=collection, data=batch)
        client.flush(collection)
        print(f"[追加] {path.name}：{len(pending)} 块")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--append", nargs="*", metavar="FILE")
    group.add_argument("--rebuild", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.dry_run and a.append is not None:
        ap.error("--append 与 --dry-run 不能同时使用")
    if a.dry_run:
        build(dry_run=True)
    else:
        with FileLock(str(ROOT / ".kb-write.lock"), timeout=60):
            if a.append is None:
                build(rebuild=a.rebuild)
            else:
                append_docs(a.append)
