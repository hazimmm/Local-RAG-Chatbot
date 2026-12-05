"""One-variable experiment: chunk size.

Two ways to change it, because the headings already make chunks tiny:
  split N  -> cut any section bigger than N tokens (the normal chunker)
  merge N  -> also glue neighbouring sections of a document together up to N

Each variant is built in a throwaway in-memory index; data/chroma is not changed.
Usage: python -m eval.chunk_experiment
"""
import json
from pathlib import Path

import chromadb

from app.db import SessionLocal
from app.ingestion.md_chunker import Chunk, chunk_markdown, count_tokens
from app.models import Document
from app.rag import bm25, vectorstore
from app.rag.retriever import retrieve
from eval.run_eval import first_relevant_rank, load_doc_names

VARIANTS = [("split", 30), ("split", 50), ("split", 100), ("split", 500),
            ("merge", 100), ("merge", 200), ("merge", 500)]
QA_SETS = {"main": "eval/qa_set.json", "lexical": "eval/qa_lexical.json"}
CONTEXT_K = 4  # how many chunks the chat sends to the model
OUT = Path("eval/results/chunk_experiment.json")


def merge_chunks(chunks: list[Chunk], target: int) -> list[Chunk]:
    """Glue neighbouring chunks while the result stays within `target` tokens.
    The merged chunk keeps every heading path, so relevance matching still works."""
    groups: list[list[Chunk]] = []
    size = 0
    for c in chunks:
        n = count_tokens(c.text)
        if groups and size + n <= target:
            groups[-1].append(c)
            size += n
        else:
            groups.append([c])
            size = n
    return [
        Chunk(g[0].doc_id, i,
              [" | ".join(" > ".join(c.heading_path) for c in g)],
              "\n\n".join(c.text for c in g))
        for i, g in enumerate(groups)
    ]


def build_chunks(docs: list[tuple[str, str]], how: str, size: int) -> list[Chunk]:
    chunks = []
    for doc_id, markdown in docs:
        if how == "split":
            # overlap is kept at 10% of the limit; it must be smaller than it
            chunks += chunk_markdown(markdown, doc_id, size, size // 10)
        else:
            chunks += merge_chunks(chunk_markdown(markdown, doc_id), size)
    return chunks


def use_temp_index(chunks: list[Chunk], name: str) -> None:
    """Point vector search and BM25 at a fresh in-memory collection."""
    vectorstore._collection = chromadb.EphemeralClient().create_collection(
        name=name, metadata={"hnsw:space": "cosine"})
    vectorstore.add_chunks(chunks)
    bm25._index = None  # its cache is keyed on chunk count, which can repeat


def evaluate(search_fn, qa: list[dict], names: dict) -> dict:
    ranks, context = [], []
    for item in qa:
        if not item["answerable"]:
            continue
        results = search_fn(item["question"], 5)
        ranks.append(first_relevant_rank(results, item["relevant"], names))
        context.append(sum(count_tokens(r["heading"] + "\n" + r["text"])
                           for r in results[:CONTEXT_K]))
    n = len(ranks)
    return {
        "n": n,
        "hit@1": sum(r == 1 for r in ranks) / n,
        "hit@3": sum(r is not None and r <= 3 for r in ranks) / n,
        "mrr": sum(1 / r for r in ranks if r) / n,
        "context_tokens": sum(context) / n,
    }


def main() -> None:
    names = load_doc_names()
    with SessionLocal() as db:
        docs = [(d.id, Path(f"data/kb/{d.id}.md").read_text(encoding="utf-8"))
                for d in db.query(Document).filter_by(status="ready")
                .order_by(Document.filename)]
    qa_sets = {k: json.loads(Path(p).read_text(encoding="utf-8"))
               for k, p in QA_SETS.items()}
    modes = {"vector": vectorstore.search,
             "rerank": lambda q, k: retrieve(q, None, k)}

    rows = []
    print(f"{'variant':10} {'chunks':>6}  {'set':8} {'mode':7} "
          f"hit@1  hit@3   MRR   ctx tokens")
    for how, size in VARIANTS:
        chunks = build_chunks(docs, how, size)
        use_temp_index(chunks, f"{how}-{size}")
        for set_name, qa in qa_sets.items():
            for mode, search_fn in modes.items():
                m = evaluate(search_fn, qa, names)
                rows.append({"variant": f"{how} {size}", "chunks": len(chunks),
                             "set": set_name, "mode": mode, **m})
                print(f"{how + ' ' + str(size):10} {len(chunks):6}  {set_name:8} "
                      f"{mode:7} {m['hit@1']:.2f}   {m['hit@3']:.2f}   "
                      f"{m['mrr']:.3f}   {m['context_tokens']:6.0f}", flush=True)

    OUT.write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
