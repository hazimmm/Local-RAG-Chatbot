from app.rag.bm25 import bm25_search
from app.rag.vectorstore import search

RRF_K = 60  # damping constant from the original RRF paper
BM25_WEIGHT = 0.5  # tuned on a small question set; re-tune if the corpus changes a lot
MIN_BM25_SCORE = 4.0  # below this top score, BM25 is treated as noise


def hybrid_search(query: str, k: int = 3, depth: int = 20,
                  bm25_weight: float = BM25_WEIGHT,
                  min_bm25_score: float = MIN_BM25_SCORE) -> list[dict]:
    """Fuse vector and BM25 rankings with Reciprocal Rank Fusion.

    Each chunk scores sum(1 / (RRF_K + rank)) over the rankings it appears in,
    so only rank positions matter, not the raw cosine/BM25 scores.
    """
    fused: dict[tuple, dict] = {}
    lexical = bm25_search(query, depth)
    if lexical[0]["score"] < min_bm25_score:
        bm25_weight = 0.0  # no confident keyword match: rely on vector alone
    rankings = ((search(query, depth), 1.0), (lexical, bm25_weight))
    for results, weight in rankings:
        for rank, r in enumerate(results, start=1):
            key = (r["doc_id"], r["heading"], r["text"])
            entry = fused.setdefault(key, {**r, "rrf": 0.0})
            entry["rrf"] += weight / (RRF_K + rank)
    return sorted(fused.values(), key=lambda r: r["rrf"], reverse=True)[:k]
