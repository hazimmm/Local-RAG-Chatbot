"""Fails if retrieval quality drops below the floors set from the baseline.

Runs the real hybrid retriever against the real index (Chroma + the corpus in
samples/ and samples/distractors/), so it needs the index to be built first.
Floors sit one question below the current scores, so a single flaky question
passes but a real drop fails. Raise them when retrieval genuinely improves.

Run: python -m pytest tests -v
"""
import json
from pathlib import Path

import pytest

from app.rag.hybrid import hybrid_search
from eval.run_eval import first_relevant_rank, load_doc_names

# set name -> (question file, floors). Current scores: main hit@5=1.00 MRR=0.958,
# lexical hit@5=1.00 MRR=0.869.
SETS = {
    "main": ("eval/qa_set.json", {"hit@5": 0.95, "mrr": 0.90}),
    "lexical": ("eval/qa_lexical.json", {"hit@5": 0.90, "mrr": 0.80}),
}


def score(path: str) -> dict:
    names = load_doc_names()
    qa = json.loads(Path(path).read_text(encoding="utf-8"))
    ranks = [
        first_relevant_rank(hybrid_search(q["question"], k=5),
                            q["relevant"], names)
        for q in qa if q["answerable"]
    ]
    return {
        "hit@5": sum(r is not None for r in ranks) / len(ranks),
        "mrr": sum(1 / r for r in ranks if r) / len(ranks),
    }


@pytest.mark.parametrize("name", SETS)
def test_hybrid_retrieval_floor(name):
    path, floors = SETS[name]
    got = score(path)
    for metric, floor in floors.items():
        assert got[metric] >= floor, (
            f"{name} {metric} fell to {got[metric]:.3f} (floor {floor})")
