"""Lexical retrieval and rank fusion over the current Milvus collection."""
import math
import re
from collections import Counter


def tokens(text):
    words = []
    for part in re.findall(r"[\u3400-\u9fff]+|[^\W_]+", text.casefold()):
        if "\u3400" <= part[0] <= "\u9fff":
            words.extend(part)
            words.extend(part[i:i + 2] for i in range(len(part) - 1))
        else:
            words.append(part)
    return words


def iter_rows(client, collection, expr, fields):
    iterator = client.query_iterator(collection_name=collection, filter=expr or "",
                                     output_fields=fields, batch_size=256,
                                     consistency_level="Strong")
    try:
        while batch := iterator.next():
            yield from batch
    finally:
        iterator.close()


def lexical_hits(client, collection, query, expr, limit):
    terms = set(tokens(query))
    fields = ["chunk_id", "doc_id", "source", "page", "text"]
    candidates = []
    frequency = Counter()
    count = total_length = 0
    for row in iter_rows(client, collection, expr, fields):
        words = tokens(row["text"])
        counts = Counter(w for w in words if w in terms)
        total_length += len(words)
        count += 1
        if counts:
            frequency.update(counts.keys())
            candidates.append((row, len(words), counts))
    if not candidates:
        return []
    average = total_length / count
    ranked = []
    for row, length, counts in candidates:
        norm = 1.2 * (0.25 + 0.75 * length / average)
        score = sum(math.log1p((count - frequency[w] + 0.5) / (frequency[w] + 0.5))
                    * tf * 2.2 / (tf + norm) for w, tf in counts.items())
        ranked.append({"id": row["chunk_id"], "entity": row, "distance": score})
    return sorted(ranked, key=lambda h: (-h["distance"], h["id"]))[:limit]


def fuse(dense, lexical, k):
    results = {}
    for name, hits in (("dense", dense), ("bm25", lexical)):
        for rank, hit in enumerate(hits, 1):
            key = hit["entity"]["chunk_id"]
            item = results.setdefault(key, {"id": key, "entity": hit["entity"],
                                            "distance": 0.0, "ranks": {}})
            item["distance"] += 1 / (60 + rank)
            item["ranks"][name] = rank
    return sorted(results.values(), key=lambda h: (-h["distance"], h["id"]))[:k]


def normalize_excerpt(text):
    return "".join(re.findall(r"[^\W_]+", text.casefold()))


def rerank(query, hits, limit):
    """Prefer coverage of the full query and remove identical normalized excerpts."""
    query_terms = {term for term in tokens(query) if len(term) > 1}
    ordered = sorted(
        hits,
        key=lambda hit: (
            -len(query_terms.intersection(tokens(hit["entity"]["text"]))),
            -hit["distance"],
            hit["id"],
        ),
    )
    results = []
    seen = set()
    for hit in ordered:
        text = normalize_excerpt(hit["entity"]["text"])
        if text and text not in seen:
            seen.add(text)
            results.append(hit)
        if len(results) == limit:
            break
    return results
