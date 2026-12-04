from app.rag.hybrid import hybrid_search


def retrieve(question: str, rewritten: str | None = None, k: int = 4) -> list[dict]:
    """Hybrid-search with the original and the rewritten question, keep best k."""
    queries = [question]
    if rewritten and rewritten.strip().lower() != question.strip().lower():
        queries.append(rewritten)
    best: dict[tuple, dict] = {}
    for q in queries:
        for r in hybrid_search(q, k):
            key = (r["doc_id"], r["heading"], r["text"])
            if key not in best or r["rrf"] > best[key]["rrf"]:
                best[key] = r
    return sorted(best.values(), key=lambda r: r["rrf"], reverse=True)[:k]
