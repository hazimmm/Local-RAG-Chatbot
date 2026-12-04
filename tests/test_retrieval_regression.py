"""Fails if retrieval quality drops below the floors set from the baseline.

Runs the real retrieve() pipeline (hybrid search + reranker) against the real
index (Chroma + the corpus in samples/ and samples/distractors/), so it needs
the index to be built first.
Floors sit one question below the current scores, so a single flaky question
passes but a real drop fails. Raise them when retrieval genuinely improves.

Run: python -m pytest tests -v
"""
import json
from pathlib import Path

import pytest

from app.rag.retriever import retrieve
from eval.run_eval import first_relevant_rank, load_doc_names

# set name -> (question file, floors). Current scores: main hit@3=1.00 hit@5=1.00
# MRR=0.944, lexical hit@3=1.00 hit@5=1.00 MRR=1.000.
SETS = {
    "main": ("eval/qa_set.json", {"hit@3": 0.95, "hit@5": 0.95, "mrr": 0.88}),
    "lexical": ("eval/qa_lexical.json", {"hit@3": 0.90, "hit@5": 0.90, "mrr": 0.90}),
}


def score(path: str) -> dict:
    names = load_doc_names()
    qa = json.loads(Path(path).read_text(encoding="utf-8"))
    ranks = [
        first_relevant_rank(retrieve(q["question"], None, 5),
                            q["relevant"], names)
        for q in qa if q["answerable"]
    ]
    return {
        "hit@3": sum(r is not None and r <= 3 for r in ranks) / len(ranks),
        "hit@5": sum(r is not None for r in ranks) / len(ranks),
        "mrr": sum(1 / r for r in ranks if r) / len(ranks),
    }


@pytest.mark.parametrize("name", SETS)
def test_retrieval_floor(name):
    path, floors = SETS[name]
    got = score(path)
    for metric, floor in floors.items():
        assert got[metric] >= floor, (
            f"{name} {metric} fell to {got[metric]:.3f} (floor {floor})")
