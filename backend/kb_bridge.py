"""
组员 D（Milvus 知识库 + 千问问答）桥接层。
直接复用仓库根目录已有的 build_kb.py、search_cli.py、hybrid_search.py、qwen_qa.py，无需重写检索与千问校验逻辑！
当设置环境变量 BACKEND_MOCK_KB=1 时启用无 Docker 离线联调桩模式，方便前端 A 在未起 Milvus 容器时调试页面。
"""
from contextlib import nullcontext
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional
from .config import BACKEND_MOCK_KB, REPO_ROOT

_RISK_KEYWORDS = ("自杀", "轻生", "自残", "不想活", "临床诊断", "开药", "抑郁症确诊")

_MOCK_CHUNKS: List[Dict[str, Any]] = [
    {
        "chunk_id": "doc07_p004_00",
        "doc_id": "doc07",
        "source": "大学生宿舍人际关系对心理健康的影响及干预策略.pdf",
        "page": 4,
        "text": "宿舍作息与生活习惯差异是引发人际冲突的主要原因。建议选择双方情绪平稳的时机采用非指责式表达沟通，并协商制定共同遵守的宿舍公约。",
    },
    {
        "chunk_id": "doc07_p006_02",
        "doc_id": "doc07",
        "source": "大学生宿舍人际关系对心理健康的影响及干预策略.pdf",
        "page": 6,
        "text": "与室友相处出现摩擦时，应先冷静梳理分歧点，避免在情绪激动时争执。可主动发起一次坦诚沟通，倾听对方感受，并尝试在作息、卫生、公共物品使用上达成双方都能接受的约定。",
    },
    {
        "chunk_id": "doc07_p007_03",
        "doc_id": "doc07",
        "source": "大学生宿舍人际关系对心理健康的影响及干预策略.pdf",
        "page": 7,
        "text": "与同学发生矛盾后，给彼此一段冷静期，再选择合适时机沟通。沟通时多用“我”语句表达感受而非指责对方，认真倾听对方立场，寻找双方需求的交集，必要时可请信任的第三方协助调解。",
    },
    {
        "chunk_id": "doc05_p002_01",
        "doc_id": "doc05",
        "source": "压力之下，择要事为之：图解指南.pdf",
        "page": 2,
        "text": "当感到压力过大或注意力难以集中时，可通过缓慢深呼吸、将注意力锚定在当下感官体验来缓解情绪风暴，并优先着手当前可控制的小行动。",
    },
    {
        "chunk_id": "doc05_p003_02",
        "doc_id": "doc05",
        "source": "压力之下，择要事为之：图解指南.pdf",
        "page": 3,
        "text": "面对考试压力，可将复习任务拆解为小目标逐个完成，避免一次性追求完美。保持规律作息与适度运动，焦虑时尝试 4-7-8 呼吸法，将注意力从担忧结果拉回当下的复习行动。",
    },
    {
        "chunk_id": "doc05_p004_03",
        "doc_id": "doc05",
        "source": "压力之下，择要事为之：图解指南.pdf",
        "page": 4,
        "text": "情绪低落时，允许自己有一段休整时间，不必强迫立刻振作。可做一些能带来小成就感的事，如整理房间、散步、与朋友倾诉。若低落情绪持续两周以上并影响生活，建议寻求学校心理咨询中心的专业帮助。",
    },

]


def catalog_write_lock():
    from filelock import FileLock

    return FileLock(str(REPO_ROOT / ".kb-write.lock"), timeout=120)


def ingest_or_retry_file(file_path: Path, expected_doc_id: str, *, already_locked: bool = False) -> Dict[str, Any]:
    """
    调用仓库 build_kb.append_docs 增量入库（或中断后幂等重试补写），返回真实 doc_id、页数和总块数。
    自动捕获 build_kb.py 中的 SystemExit 转为普通异常，避免中断 FastAPI 进程。
    """
    if BACKEND_MOCK_KB:
        txt = file_path.read_text(encoding="utf-8", errors="ignore").strip() if file_path.suffix.lower() != ".pdf" else f"PDF 演示内容：{file_path.name}"
        if not txt:
            raise ValueError(f"{file_path.name} 没有可导入片段")
        cid = f"{expected_doc_id}_p001_00"
        if not any(c["chunk_id"] == cid for c in _MOCK_CHUNKS):
            _MOCK_CHUNKS.append({"chunk_id": cid, "doc_id": expected_doc_id, "source": file_path.name, "page": 1, "text": txt[:500]})
        return {"doc_id": expected_doc_id, "page_count": 1, "chunk_count": 1}

    import build_kb
    from hybrid_search import iter_rows
    from pymilvus import MilvusClient

    lock = nullcontext() if already_locked else catalog_write_lock()
    try:
        with lock:
            build_kb.append_docs([str(file_path)])
            cli = MilvusClient(uri=build_kb.URI)
            collection = build_kb.active_collection()
            expr = "source == " + json.dumps(file_path.name, ensure_ascii=False)
            try:
                rows = list(iter_rows(cli, collection, expr, ["chunk_id", "doc_id", "page"]))
            finally:
                cli.close()
    except SystemExit as exc:
        raise RuntimeError(str(exc) or "知识库追加失败") from exc

    if not rows:
        raise RuntimeError(f"入库后未在集合 {collection} 中查到 {file_path.name} 的片段")
    real_doc_id = rows[0]["doc_id"]
    max_page = max((int(r.get("page") or 1) for r in rows), default=1)
    return {"doc_id": real_doc_id, "page_count": max_page, "chunk_count": len(rows)}


def _format_hits(hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    evidences: List[Dict[str, Any]] = []
    for idx, h in enumerate(hits, start=1):
        ent = h["entity"]
        src = ent.get("source", "")
        is_pdf = Path(src).suffix.lower() == ".pdf"
        has_ranks = "ranks" in h and isinstance(h["ranks"], dict)
        evidences.append(
            {
                "id": idx,
                "chunk_id": ent.get("chunk_id", ""),
                "doc_id": ent.get("doc_id", ""),
                "source": src,
                "page": int(ent["page"]) if (is_pdf and ent.get("page")) else None,
                "score": round(float(h.get("distance", 0.0)), 4),
                "score_type": "RRF" if has_ranks else "COSINE",
                "ranks": h.get("ranks") if has_ranks else None,
                "excerpt": ent.get("text", ""),
            }
        )
    return evidences


def _mock_generate_answer(question: str, evidences: List[Dict[str, Any]]) -> str:
    """模拟千问基于证据生成归纳式回答（仅 BACKEND_MOCK_KB=1 时使用）。
    真实模式由 qwen_qa.answer_question 调用千问 API 生成，带引用逐字校验。"""
    if not evidences:
        return ""
    used = evidences[:2]
    tips: List[str] = []
    for ev in used:
        text = ev.get("excerpt", "")
        seg = re.split(r"[。；！？!?]", text)[0].strip()
        if len(seg) > 46:
            seg = seg[:46] + "…"
        if seg:
            tips.append(f"{seg} [{ev['id']}]")
    lead = f"针对「{question}」，结合检索到的资料，可参考以下建议："
    body = "；".join(tips)
    tail = "。以上内容来自知识库资料，建议结合自身实际情况灵活调整；如困扰持续，可联系学校心理咨询中心获得进一步支持。"
    return lead + body + tail


_MOCK_STOP_CHARS = set("的了是在和与及或么呢呀吧啊哦很都就也还又再向把被让对从到给为以因所如果不这那我你他她它有没")


def _mock_rank_orders(question: str, pool: List[Dict[str, Any]]):
    """模拟两路检索排名，与真实 hybrid_search.py 行为对齐：
    - dense 路：bigram 语义重叠 + 同文档语义关联（模拟向量近邻），召回更宽
    - bm25 路：去停用字后的单字字面命中（无文档关联），命中更精
    返回 (dense_order, bm25_order)，均为按相关度降序的 chunk 列表。"""
    clean_q = re.sub(r"\s+", "", question)
    # dense 路：bigram 语义匹配 + 同文档关联 bonus
    bigrams = {clean_q[i : i + 2] for i in range(len(clean_q) - 1)} if len(clean_q) >= 2 else {clean_q}
    dense_score = {c["chunk_id"]: sum(1 for bg in bigrams if bg in c["text"]) for c in pool}
    hit_doc_best = {c["doc_id"]: dense_score[c["chunk_id"]] for c in pool if dense_score[c["chunk_id"]] > 0}
    for c in pool:
        if dense_score[c["chunk_id"]] == 0:
            dense_score[c["chunk_id"]] = round(hit_doc_best.get(c["doc_id"], 0) * 0.4, 4)
    dense_order = [c for c in sorted(pool, key=lambda c: (-dense_score[c["chunk_id"]], c["chunk_id"])) if dense_score[c["chunk_id"]] > 0]
    # bm25 路：关键词单字精确命中（去停用字，不给文档关联）
    keywords = {ch for ch in clean_q if "\u4e00" <= ch <= "\u9fff" and ch not in _MOCK_STOP_CHARS}
    bm25_score = {c["chunk_id"]: sum(1 for kw in keywords if kw in c["text"]) for c in pool}
    bm25_order = [c for c in sorted(pool, key=lambda c: (-bm25_score[c["chunk_id"]], c["chunk_id"])) if bm25_score[c["chunk_id"]] > 0]
    return dense_order, bm25_order, dense_score


def _mock_search_and_answer(question: str, doc_id: Optional[str], mode: str, top_k: int, allowed_doc_ids=None) -> Dict[str, Any]:
    pool = [c for c in _MOCK_CHUNKS if (not doc_id or c["doc_id"] == doc_id)
            and (allowed_doc_ids is None or c["doc_id"] in allowed_doc_ids)]
    dense_order, bm25_order, dense_scores = _mock_rank_orders(question, pool)

    if mode == "dense":
        # 纯向量模式：仅 dense 路，不带 ranks（score_type 会显示为 COSINE）
        hits = []
        for rank, c in enumerate(dense_order, 1):
            hits.append({"id": c["chunk_id"], "entity": c, "distance": round(dense_scores[c["chunk_id"]] * 0.08 + 1 / (60 + rank), 4)})
        hits = hits[:top_k]
    else:
        # hybrid 模式：dense + bm25 两路 RRF 融合（公式与 hybrid_search.fuse 一致），带 ranks
        fused: Dict[str, Dict[str, Any]] = {}
        for name, ordered in (("dense", dense_order), ("bm25", bm25_order)):
            for rank, c in enumerate(ordered, 1):
                item = fused.setdefault(c["chunk_id"], {"id": c["chunk_id"], "entity": c, "distance": 0.0, "ranks": {}})
                item["distance"] = round(item["distance"] + 1 / (60 + rank), 4)
                item["ranks"][name] = rank
        hits = sorted(fused.values(), key=lambda h: (-h["distance"], h["id"]))[:top_k]

    evidences = _format_hits(hits)
    if not evidences:
        return {
            "status": "NO_HITS" if mode != "qa" else "INSUFFICIENT_EVIDENCE",
            "answer": None,
            "notice": "证据不足，无法回答。",
            "evidences": [],
            "timing_ms": {"retrieval_ms": 2, "generation_ms": 0},
        }
    if mode in ("hybrid", "dense"):
        return {"status": "OK", "answer": None, "notice": None, "evidences": evidences, "timing_ms": {"retrieval_ms": 2, "generation_ms": 0}}
    if "模拟超时" in question or "模拟失败" in question:
        return {
            "status": "ANSWER_UNAVAILABLE",
            "answer": None,
            "notice": "千问回答暂不可用，下面是本轮检索片段。",
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": 2, "generation_ms": 0},
        }
    # Offline examples cannot verify time-sensitive facts or precise quantities.
    if re.search(r"多少|几[个名位天次]|余号|余额|实时", question):
        return {"status": "INSUFFICIENT_EVIDENCE", "answer": None,
                "notice": "离线演示无法核实所问的具体数据。", "evidences": evidences,
                "timing_ms": {"retrieval_ms": 2, "generation_ms": 0}}
    return {
        "status": "OK",
        "answer": _mock_generate_answer(question, evidences),
        "notice": "当前为 BACKEND_MOCK_KB=1 离线联调模式（回答为模拟归纳，非千问实时生成）",
        "evidences": evidences,
        "timing_ms": {"retrieval_ms": 2, "generation_ms": 5},
    }


_CAMPUS_TIME = re.compile(r"今天|今晚|今早|今晨|明天|明晚|后天|本周|下周|本学期|下学期|实时|目前|当前|还有")
_CAMPUS_OPERATIONS = re.compile(r"预约|报修|工单|补考|空座|座位|值班|调解专线")
_SPECIFIC_RECORD = re.compile(r"余号|多少|几个|几月|几日|几点|哪天|编号|人数|姓名|分机号|电话号码|还剩")
_ASKS_FOR_METHOD = re.compile(r"怎么|如何|什么办法|什么方法|能做什么|怎样")
_PRACTICAL_SEARCH_TERMS = (
    (re.compile(r"情绪(?:很|有点|比较)?低落|心情(?:很|有点|比较)?(?:低落|不好)|提不起劲|难过"),
     "情绪低落 难过 悲伤 如何照顾自己 压力 着陆 练习 呼吸 关注周围"),
    (re.compile(r"(?:考试|考前).{0,8}(?:焦虑|压力|紧张)"),
     "考试焦虑 考试压力 学习目标 目标设置 应对方法"),
)


def requires_campus_record(question: str) -> bool:
    return bool(_CAMPUS_TIME.search(question) and _CAMPUS_OPERATIONS.search(question)
                and _SPECIFIC_RECORD.search(question))


def practical_search_query(question: str, search_question: str) -> str | None:
    """Add corpus vocabulary to everyday requests for coping methods."""
    if not _ASKS_FOR_METHOD.search(question) or requires_campus_record(question):
        return None
    for topic, terms in _PRACTICAL_SEARCH_TERMS:
        if topic.search(search_question):
            return f"{search_question} {terms}"
    return None


def merge_practical_hits(original, practical, limit, *, deduplicate=False):
    """Prioritize methods and keep a slot for the original query when possible."""
    from hybrid_search import normalize_excerpt

    practical_first = min(3, max(1, limit - 1))
    ordered = [*practical[:practical_first], *original[:1], *practical[practical_first:], *original[1:]]
    unique = []
    seen = set()
    for hit in ordered:
        entity = hit["entity"]
        key = normalize_excerpt(entity["text"]) if deduplicate else entity["chunk_id"]
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(hit)
        if len(unique) == limit:
            break
    return unique


def query_and_answer(
    question: str,
    doc_id: Optional[str] = None,
    mode: str = "qa",
    top_k: int = 5,
    allowed_doc_ids: set[str] | None = None,
    previous_question: str | None = None,
    rerank_candidates: bool = False,
) -> Dict[str, Any]:
    """调用仓库 search_cli.run_search + qwen_qa.answer_question 完成检索与引用问答。"""
    if any(k in question for k in _RISK_KEYWORDS):
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "answer": None,
            "notice": "本系统仅提供日常情绪与人际沟通资料查阅，不做临床诊断或紧急干预。如遇严重心理困扰或危机，请立即联系学校心理咨询中心、辅导员或专业医疗机构。",
            "evidences": [],
            "timing_ms": {"retrieval_ms": 1, "generation_ms": 0},
        }

    if BACKEND_MOCK_KB:
        return _mock_search_and_answer(question, doc_id, mode, top_k, allowed_doc_ids)

    import build_kb
    import qwen_qa
    import search_cli
    from pymilvus import MilvusClient

    cli = MilvusClient(uri=build_kb.URI)
    collection = build_kb.active_collection()
    if not cli.has_collection(collection):
        cli.close()
        raise RuntimeError(f"Milvus 集合 {collection} 尚未初始化，请先运行 python build_kb.py")

    if doc_id:
        expr = f"doc_id == {json.dumps(doc_id, ensure_ascii=False)}"
    elif allowed_doc_ids is not None:
        expr = f"doc_id in {json.dumps(sorted(allowed_doc_ids), ensure_ascii=False)}"
    else:
        expr = None
    search_mode = "dense" if mode == "dense" else "hybrid"
    search_question = f"{previous_question} {question}" if previous_question else question
    details: dict[str, str] = {}
    try:
        if allowed_doc_ids == set():
            hits, cost_ms = [], 0
        else:
            count = min(50, top_k * 3) if rerank_candidates and search_mode == "hybrid" else top_k
            hits, cost_ms = search_cli.run_search(
                cli, search_question, k=count, ef=64, expr=expr, mode=search_mode, details=details, collection=collection,
            )
            if count != top_k:
                from hybrid_search import rerank

                hits = rerank(search_question, hits, top_k)
            practical_query = practical_search_query(question, search_question) if mode == "qa" else None
            if practical_query:
                extra_start = time.perf_counter()
                practical_details: dict[str, str] = {}
                try:
                    practical_hits, _ = search_cli.run_search(
                        cli, practical_query, k=count, ef=64, expr=expr, mode=search_mode,
                        details=practical_details, collection=collection,
                    )
                except Exception:
                    logging.getLogger(__name__).warning("补充检索失败，已保留原问题的检索结果。", exc_info=True)
                else:
                    hits = merge_practical_hits(hits, practical_hits, top_k, deduplicate=rerank_candidates)
                    if "notice" in practical_details:
                        details.setdefault("notice", practical_details["notice"])
                finally:
                    cost_ms += (time.perf_counter() - extra_start) * 1000
    finally:
        cli.close()
    retrieval_ms = max(1, int(round(cost_ms)))
    evidences = _format_hits(hits)
    search_notice = details.get("notice")

    def combined_notice(message):
        return f"{search_notice} {message}" if search_notice else message

    if not evidences:
        return {
            "status": "NO_HITS" if mode != "qa" else "INSUFFICIENT_EVIDENCE",
            "answer": None,
            "notice": combined_notice(qwen_qa.NO_ANSWER if mode == "qa" else "当前筛选范围内未检索到匹配片段。"),
            "evidences": [],
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": 0},
        }

    if mode in ("hybrid", "dense"):
        return {
            "status": "OK",
            "answer": None,
            "notice": details.get("notice"),
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": 0},
        }

    if requires_campus_record(question):
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "answer": None,
            "notice": combined_notice("证据不足。请以学校业务系统或最新通知为准。"),
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": 0},
        }

    if build_kb.EMB_BACKEND == "hash":
        return {
            "status": "ANSWER_UNAVAILABLE",
            "answer": None,
            "notice": "当前 EMB_BACKEND=hash 为伪向量演示模式，千问问答需配置真实向量编码，以下展示检索片段。",
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": 0},
        }

    t1 = time.perf_counter()
    diagnostics = {}
    try:
        ans = qwen_qa.answer_question(
            qwen_qa.get_service_client(), question, hits,
            previous_question=previous_question, diagnostics=diagnostics,
        )
    except ValueError as exc:
        return {
            "status": "ANSWER_UNAVAILABLE",
            "answer": None,
            "notice": combined_notice(f"{exc} 已保留本轮检索片段。"),
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": 0},
        }
    gen_ms = max(1, int((time.perf_counter() - t1) * 1000))

    if ans == qwen_qa.NO_ANSWER:
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "answer": None,
            "notice": combined_notice(qwen_qa.NO_ANSWER),
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": gen_ms},
        }
    if ans == qwen_qa.UNAVAILABLE:
        return {
            "status": "ANSWER_UNAVAILABLE",
            "answer": None,
            "notice": combined_notice(qwen_qa.unavailable_notice(diagnostics.get("failure"))),
            "evidences": evidences,
            "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": gen_ms},
        }
    return {
        "status": "OK",
        "answer": ans,
        "notice": details.get("notice"),
        "evidences": evidences,
        "timing_ms": {"retrieval_ms": retrieval_ms, "generation_ms": gen_ms},
    }
