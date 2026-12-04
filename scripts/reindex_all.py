"""Re-chunk and re-embed every ready document from its saved markdown.

Use after changing the chunker. Usage: python -m scripts.reindex_all
"""
from pathlib import Path

from app.db import SessionLocal
from app.ingestion.md_chunker import chunk_markdown
from app.models import Document
from app.rag.vectorstore import reindex_document

KB_DIR = Path("data/kb")

with SessionLocal() as db:
    for doc in db.query(Document).filter_by(status="ready").all():
        markdown = (KB_DIR / f"{doc.id}.md").read_text(encoding="utf-8")
        chunks = chunk_markdown(markdown, doc.id)
        reindex_document(doc.id, chunks)
        print(f"{doc.filename}: {doc.chunk_count} -> {len(chunks)} chunks")
        doc.chunk_count = len(chunks)
    db.commit()
