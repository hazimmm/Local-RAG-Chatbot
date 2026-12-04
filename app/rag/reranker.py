from fastembed.rerank.cross_encoder import TextCrossEncoder

# Small cross-encoder (80 MB, runs on CPU via onnxruntime). Picked by
# eval/rerank_experiment.py: same accuracy as the 12-layer and bge-base models,
# at a fraction of the latency.
MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"

_encoder: TextCrossEncoder | None = None


def rerank(question: str, candidates: list[dict], k: int) -> list[dict]:
    """Re-score candidates by reading question and chunk together; keep best k."""
    global _encoder
    if _encoder is None:
        _encoder = TextCrossEncoder(model_name=MODEL)
    docs = [c["heading"] + "\n" + c["text"] for c in candidates]
    scores = list(_encoder.rerank(question, docs))
    ranked = sorted(zip(scores, candidates), key=lambda p: p[0], reverse=True)
    return [{**c, "rerank": float(s)} for s, c in ranked[:k]]
