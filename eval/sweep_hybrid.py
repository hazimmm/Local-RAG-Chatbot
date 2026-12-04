"""Sweep BM25 cleanup options and fusion weight; print MRR / hit@1 per set."""
import json
from pathlib import Path

from app.rag import bm25
from app.rag.bm25 import bm25_search
from app.rag.hybrid import hybrid_search
from app.rag.vectorstore import search
from eval.run_eval import first_relevant_rank, load_doc_names

SETS = {"main": "eval/qa_set.json", "lex": "eval/qa_lexical.json"}


def evaluate(fn, qa, names):
    ranks = [first_relevant_rank(fn(q["question"], 5), q["relevant"], names)
             for q in qa if q["answerable"]]
    mrr = sum(1 / r for r in ranks if r) / len(ranks)
    return mrr, sum(r == 1 for r in ranks) / len(ranks)


def main():
    names = load_doc_names()
    qa = {n: json.loads(Path(p).read_text(encoding="utf-8")) for n, p in SETS.items()}

    def report(label, fn):
        cells = []
        for n in SETS:
            mrr, h1 = evaluate(fn, qa[n], names)
            cells.append(f"{n}: MRR={mrr:.3f} hit@1={h1:.2f}")
        print(f"{label:34} " + "   ".join(cells))

    report("vector only", search)
    for w in (0.5, 1.0):
        for gate in (0.0, 4.0, 4.5, 5.0, 6.0, 7.0):
            report(f"hybrid w={w} gate>={gate}",
                   lambda q, k, w=w, g=gate: hybrid_search(
                       q, k, bm25_weight=w, min_bm25_score=g))


if __name__ == "__main__":
    main()
