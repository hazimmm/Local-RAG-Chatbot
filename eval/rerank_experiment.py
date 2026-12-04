"""Compare hybrid retrieval with and without a cross-encoder reranker.

Usage: python -m eval.rerank_experiment [model ...]
"""
import json
import sys
import time
from pathlib import Path

from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.rag.hybrid import hybrid_search
from eval.run_eval import first_relevant_rank, load_doc_names

SETS = {"main": "eval/qa_set.json", "lex": "eval/qa_lexical.json"}
POOL = 20  # candidates handed to the reranker
DEFAULT_MODELS = [
    "Xenova/ms-marco-MiniLM-L-6-v2",
    "Xenova/ms-marco-MiniLM-L-12-v2",
    "BAAI/bge-reranker-base",
]


def rerank(encoder, question: str, candidates: list[dict], k: int) -> list[dict]:
    docs = [c["heading"] + "\n" + c["text"] for c in candidates]
    scores = list(encoder.rerank(question, docs))
    order = sorted(range(len(candidates)), key=lambda i: scores[i], reverse=True)
    return [candidates[i] for i in order[:k]]


def evaluate(fn, qa, names):
    ranks, t0 = [], time.time()
    for q in qa:
        if q["answerable"]:
            ranks.append(first_relevant_rank(fn(q["question"]), q["relevant"], names))
    secs = (time.time() - t0) / len(ranks)
    return {
        "mrr": sum(1 / r for r in ranks if r) / len(ranks),
        "hit@1": sum(r == 1 for r in ranks) / len(ranks),
        "hit@5": sum(r is not None for r in ranks) / len(ranks),
        "sec/q": secs,
    }


def main() -> None:
    models = sys.argv[1:] or DEFAULT_MODELS
    names = load_doc_names()
    qa = {n: json.loads(Path(p).read_text(encoding="utf-8")) for n, p in SETS.items()}

    def report(label, fn):
        cells = []
        for n in SETS:
            r = evaluate(fn, qa[n], names)
            cells.append(f"{n}: MRR={r['mrr']:.3f} hit@1={r['hit@1']:.2f} "
                         f"hit@5={r['hit@5']:.2f} {r['sec/q']:.2f}s/q")
        print(f"{label:34} " + "   ".join(cells), flush=True)

    report("hybrid (no rerank)", lambda q: hybrid_search(q, 5))
    for model in models:
        encoder = TextCrossEncoder(model_name=model)
        report(model.split("/")[-1],
               lambda q, e=encoder: rerank(e, q, hybrid_search(q, POOL), 5))


if __name__ == "__main__":
    main()
