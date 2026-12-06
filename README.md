# Local RAG Chatbot

A fully local Retrieval-Augmented Generation (RAG) chatbot with an **admin portal** (upload documents) and a **user portal** (chat with citations). The language model and embeddings run locally through [Ollama](https://ollama.com); no external APIs.

This is the `deploy` branch: the application only. Tests, evaluation scripts, experiments and the sample corpus live on `main`.

## How it works

```
Admin portal (Streamlit) --upload--> FastAPI --> markitdown --> heading-aware chunker --> ChromaDB
User portal  (Streamlit) --question--> FastAPI /chat
    --> rewrite follow-ups --> vector + BM25 search --> RRF fusion --> cross-encoder rerank (top 4)
    --> llama3.2:3b answers with [n] citations --> streamed to the portal over SSE
```

- Uploaded files (pdf, docx, xlsx, md, ...) become Markdown and are split at headings into chunks of about 500 tokens.
- Search is hybrid (nomic-embed-text vectors plus BM25), fused with Reciprocal Rank Fusion, then reranked by a small cross-encoder (MiniLM-L-6, CPU).
- Users, documents and chat history are in SQLite; auth is JWT with `admin` and `user` roles.

## Requirements

- Python 3.12
- [Ollama](https://ollama.com) running, with the models pulled:

```bash
ollama pull llama3.2:3b
ollama pull nomic-embed-text
```

- Internet access on the first run: a tokenizer and the 80 MB reranker are downloaded from Hugging Face and cached.
- About 8 GB of free RAM for the 3B model on CPU; a GPU makes answers much faster.

## Install

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configure

Settings are environment variables (see `.env.example`). Nothing is required in development; **in production set at least these**:

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `production` makes the API refuse to start with a missing, default or short `JWT_SECRET` |
| `JWT_SECRET` | placeholder | Signs login tokens. Use 32+ random bytes: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `DATA_DIR` | `data` | Database, uploads, markdown copies and the vector index |
| `OLLAMA_HOST` | `http://localhost:11434` | Where Ollama runs |
| `CHAT_MODEL` / `EMBED_MODEL` | `llama3.2:3b` / `nomic-embed-text` | Changing `EMBED_MODEL` requires `python -m scripts.reindex_all` |
| `MAX_UPLOAD_MB` | `25` | Largest accepted upload |
| `API_URL` | `http://localhost:8000` | Read by the two portals: where the API is |

## Run

```bash
python -m scripts.create_user admin admin        # first admin; asks for a password
python -m scripts.create_user alice user         # regular users

uvicorn app.api.main:app --host 127.0.0.1 --port 8000
streamlit run frontend/admin_app.py --server.port 8501    # upload documents
streamlit run frontend/chat_app.py  --server.port 8502    # chat
```

The portals bind to `localhost` (`.streamlit/config.toml`). To reach them from other machines set `STREAMLIT_SERVER_ADDRESS=0.0.0.0` and put everything behind a reverse proxy that provides HTTPS; the app has no TLS or rate limiting of its own. Keep the API port private if only the portals need it.

After changing the chunker or `EMBED_MODEL`: `python -m scripts.reindex_all`.

## Data and backups

Everything lives under `DATA_DIR`: `app.db` (users, documents, chat history), `raw/` (original uploads), `kb/` (Markdown copies) and `chroma/` (vector index). Back up the whole folder while the API is stopped. If `chroma/` is lost, `scripts.reindex_all` rebuilds it from `kb/`.

## Known limits

- Answers come from a 3B model: it can misread table ranges, and for questions the documents do not cover it sometimes hedges instead of saying it does not know. Always check the cited sources for important answers. A larger `CHAT_MODEL` is the main way to improve this.
- PDFs convert to plain text, so their chunks have no heading path.
- The BM25 confidence threshold (`app/rag/hybrid.py`) was tuned on a small corpus; re-tune it if the knowledge base grows a lot.
- SQLite and a single API process suit a small team, not heavy concurrent use.
