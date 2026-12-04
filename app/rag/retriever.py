from app.rag.hybrid import hybrid_search
from app.rag.reranker import rerank

POOL = 20  # candidates per query handed to the reranker


def retrieve(question: str, rewritten: str | None = None, k: int = 4) -> list[dict]:
    """Hybrid-search with the original and rewritten question, then rerank.

    Candidates from both searches are pooled and scored against the user's
    original question, so the rewrite widens recall without steering the order.
    """
    queries = [question]
    if rewritten and rewritten.strip().lower() != question.strip().lower():
        queries.append(rewritten)
    pool: dict[tuple, dict] = {}
    for q in queries:
        for r in hybrid_search(q, POOL):
            key = (r["doc_id"], r["heading"], r["text"])
            if key not in pool or r["rrf"] > pool[key]["rrf"]:
                pool[key] = r
    return rerank(question, list(pool.values()), k)
