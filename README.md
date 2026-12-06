# Local RAG Chatbot

A fully local Retrieval-Augmented Generation (RAG) chatbot with an **admin portal** (upload documents) and a **user portal** (ChatGPT-style chat). No paid APIs: the LLM and embeddings run locally through Ollama, on CPU.

Built as a learning project to understand RAG end to end: ingest, chunk, embed, retrieve, generate, **and measure whether it works**. The evaluation is the part this README spends the most time on.

## How it works

```mermaid
flowchart LR
  subgraph Ingest
    A["Admin portal (Streamlit)"] -->|upload| B["FastAPI"]
    B --> C["markitdown: file to Markdown"]
    C --> D["Heading-aware chunker"]
    D --> E[("ChromaDB vectors")]
  end
  subgraph Query
    U["User portal (Streamlit)"] -->|question| Q["FastAPI /chat"]
    Q --> R["Rewrite follow-ups"]
    R --> V["Vector search"]
    R --> L["BM25 keyword search"]
    V --> F["RRF fusion, BM25 gated"]
    L --> F
    F --> X["Cross-encoder reranker: top 20 to top 4"]
    X --> G["llama3.2:3b answers with citations"]
    G -->|tokens over SSE| U
  end
```

- Uploaded files become Markdown, which is split at headings into chunks of about 500 tokens (50 overlap) that keep their heading path.
- Search is **hybrid**: nomic-embed-text vectors in ChromaDB plus a from-scratch BM25 over the same chunks, fused with weighted Reciprocal Rank Fusion. BM25 is ignored for a query when its best score is below 4.0 (no rare-term match, so it is mostly noise).
- The top 20 candidates are re-scored by a small cross-encoder (MiniLM-L-6, 80 MB, CPU) and the best 4 go to the LLM.
- Follow-up questions ("and for sick leave?") are rewritten using earlier user questions. Candidates from the original and the rewritten question are pooled and reranked against the original.
- Answers stream token by token over Server-Sent Events. Users, documents and chat history live in SQLite. Auth is JWT with admin and user roles.

| Layer | Choice |
|---|---|
| LLM | Ollama, `llama3.2:3b` (CPU) |
| Embeddings | Ollama, `nomic-embed-text` |
| Vector DB | ChromaDB (persistent) |
| Keyword search | BM25, written from scratch (`app/rag/bm25.py`) |
| Reranker | `Xenova/ms-marco-MiniLM-L-6-v2` via fastembed (onnxruntime) |
| App DB | SQLite via SQLAlchemy |
| Backend | FastAPI |
| UI | Streamlit (admin and user apps) |
| Doc to Markdown | `markitdown` |

## Results

Everything below was measured on a small fictional corpus ("Acme Bank": 10 documents in docx, pdf, xlsx and md, 50 chunks). Three of the documents are **distractors**: similar topics (insurance FAQ, procurement policy, facilities guide) meant to confuse retrieval. Reproduction commands are further down.

### Retrieval

Is the right chunk in the top results? Two question sets: a **main golden set** (30 answerable questions: paraphrases, tables, negation, cross-document, PDF, and others) and a **lexical set** (14 questions built around exact identifiers, numbers and rare words, which is where keyword search should shine).

Main golden set (n = 30):

| Retrieval | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| Vector only | 0.93 | 0.97 | 1.00 | 0.958 |
| BM25 only | 0.57 | 0.67 | 0.90 | 0.668 |
| Hybrid (RRF + gate) | 0.93 | 0.97 | 1.00 | 0.958 |
| **Hybrid + reranker (current)** | 0.90 | **1.00** | 1.00 | 0.944 |

Lexical set (n = 14):

| Retrieval | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| Vector only | 0.71 | 0.79 | 0.93 | 0.782 |
| BM25 only | 0.93 | 1.00 | 1.00 | 0.964 |
| Hybrid (RRF + gate) | 0.79 | 1.00 | 1.00 | 0.869 |
| **Hybrid + reranker (current)** | **1.00** | 1.00 | 1.00 | **1.000** |

What the numbers say:
- **Neither method wins alone.** BM25 is the best single method on identifier questions (0.96 MRR) and the worst on paraphrases (0.67), because "ill for a week" shares no words with "sick leave". Vector search is the reverse.
- **Plain fusion made things worse at first.** Equal-weight RRF dropped main-set MRR from 0.958 to 0.855, since a noisy BM25 ranking pushed good vector results down. Two fixes recovered it: dropping stopwords and headings from BM25's text, and the confidence gate (BM25 only votes when it has a strong keyword match).
- **The reranker fixes the remaining identifier misses** (such as "What is extension 4200 for?") and lifts hit@3 on the main set to 1.00. It costs about 0.5 s per query on CPU; the 12-layer and bge-base rerankers were no more accurate and roughly 2 and 10 times slower.
- It is a small trade: hit@1 on the main set slipped from 0.93 to 0.90 (two fee-table questions moved from rank 1 to rank 2, both still in the top 4 that the LLM sees).

### Generation

The retrieved chunks go to a 3B model on 36 questions (30 answerable, 6 unanswerable). One run per row.

| Retrieval used | Correct (of 30) | False refusals | Correct refusals (of 6) | Numbers grounded | Quotes verified |
|---|---|---|---|---|---|
| Vector only | 27 | 0 | 5 | 30/31 | 25/31 |
| Hybrid | 28 | 0 | 5 | 30/31 | 27/31 |
| Hybrid + reranker | 27 | 0 | 5 | 29/31 | 27/31 |

"Correct" means the answer was not a refusal and contains the expected key facts. "Numbers grounded" means every number in the answer appears in the retrieved context or the question. "Quotes verified" means each claim can be backed by a sentence copied word for word from the context.

**Read this table as: no measurable change in answers.** Differences of one question are within the run-to-run noise of a 3B model on 30 questions. The retrieval gains above are real; whether they reach the answer depends on the generator, which is the bottleneck here.

### How faithfulness was measured

Asking the same 3B model whether an answer is faithful did not work. I hand-labeled the 31 non-refused answers and compared automated checks against my labels:

| Check | Agrees with hand labels | Caught unfaithful | False alarms |
|---|---|---|---|
| 3B LLM as judge | 39% (12/31) | 2/2 | 19/29 |
| Number grounding (code) | **97% (30/31)** | 1/2 | 0/29 |
| Quote verification (LLM + string match) | 74% (23/31) | 0/2 | 6/29 |

The LLM judge says almost everything is unfaithful, so its 10/31 faithful score in the raw results files is not meaningful and is kept only for the record. Number grounding is the most trustworthy check. Only 2 of the 31 labeled answers were truly unfaithful, so the "caught" columns are weak evidence.

## Experiments

One setting changed at a time, against the current defaults.

### Chunk size

The chunker cuts at headings first and only cuts again if a section exceeds the limit. Sections in this corpus are tiny (median 31 tokens, largest 200), so lowering the limit from 500 to 200 changes nothing. To test bigger chunks, the experiment also **merges** neighbouring sections of a document up to a target size. Each variant is built in a temporary in-memory index (`eval/chunk_experiment.py`).

With hybrid + reranker; "tokens" is the mean size of the top 4 chunks (main / lexical):

| Variant | Chunks | Main hit@1 / hit@3 / MRR | Lexical hit@1 / hit@3 / MRR | Tokens |
|---|---|---|---|---|
| split 30 | 89 | 0.83 / 0.97 / 0.903 | 0.93 / 1.00 / 0.964 | 136 / 120 |
| split 50 | 58 | 0.90 / 0.97 / 0.942 | 1.00 / 1.00 / 1.000 | 170 / 185 |
| split 100 | 52 | 0.87 / 1.00 / 0.928 | 1.00 / 1.00 / 1.000 | 191 / 241 |
| **split 500 (current)** | 50 | 0.90 / 1.00 / 0.944 | 1.00 / 1.00 / 1.000 | 215 / 310 |
| merge 100 | 23 | 0.83 / 1.00 / 0.911 | 1.00 / 1.00 / 1.000 | 468 / 476 |
| merge 200 | 12 | 0.83 / 1.00 / 0.906 | 0.79 / 0.93 / 0.875 | 875 / 898 |
| merge 500 | 10 | 0.83 / 1.00 / 0.911 | 0.79 / 1.00 / 0.881 | 1019 / 1072 |

- **Merging sections hurt ranking** and sent 1.5 to 5 times more text to the model. With vector search alone the drop is larger (lexical MRR 0.782 at the default, 0.600 at merge 200); the reranker hides part of it.
- **Splitting very small (30) hurt too.**
- The differences among split 50, 100 and 500 are one or two questions, so the default stays. Splitting the one large PDF section (split 100) helped vector-only lexical MRR (0.782 to 0.893) but not the full pipeline.
- Overlap was kept at 10% of the limit; it was not tested on its own.

### Top-k (chunks sent to the model)

| | k=2 | **k=4 (current)** | k=6 |
|---|---|---|---|
| Main set recall of needed chunks | 0.950 | 1.000 | 1.000 |
| Mean context tokens (main set) | 124 | 215 | 321 |
| Correct answers (of 30) | 27 | 27 | 28 |
| False refusals | 1 | 0 | 0 |
| Correct refusals (of 6) | 5 | 5 | 5 |
| Numbers grounded | 30/30 | 29/31 | 31/31 |
| Quotes verified | 23/30 | 27/31 | 27/31 |

k=4 stays. k=2 refused one question because a needed chunk was missing. k=6 adds no needed chunks, and its one extra correct answer is on a question whose chunks k=4 had already retrieved, so it is likely run-to-run variation. On the unanswerable question about extra leave after 10 years, k=6 stated an entitlement the documents do not give, where k=2 and k=4 said the policy does not specify it (a single example). In these runs k=2 averaged 11 s per question and k=6 22 s, including the judge call.

## Known limits

- **The 3B model is the bottleneck.** Two golden questions still fail with the right chunk retrieved. A range lookup in a table ("who signs off on 1,500 dollars?", rows "201 to 2,000 / Over 2,000") gets answered with the wrong row. A question with no answer in the documents gets a hedge instead of the exact refusal sentence, so the strict refusal metric marks it wrong. A bigger model is the real fix, but there is no GPU here.
- **Tried and reverted:** rewriting table rows as sentences at ingestion. It fixed the range lookup but made the model refuse a simple fee question, and subject-first variants just moved the problem. No net gain, so it is not in the code.
- **PDFs have no headings.** markitdown outputs PDFs as plain text, so their chunks have an empty heading path (pinned down in `tests/test_conversion.py`).
- **Small evaluation sets, no held-out data.** 30 + 14 questions, and settings such as the BM25 gate threshold (4.0), BM25 weight (0.5) and reranker choice were picked by looking at these same questions. Treat the direction of the results as solid and the decimals as rough. The gate threshold depends on corpus size, so re-run `eval/sweep_hybrid.py` if the corpus grows a lot.
- **Metadata filters** (restrict a search to one document) are not implemented.
- **Security:** `JWT_SECRET` defaults to a placeholder for local development. With `APP_ENV=production` the API refuses to start unless it is set to a random value of at least 32 bytes (see `.env.example`). There is no HTTPS or rate limiting; put it behind a reverse proxy for shared use.

## Project structure

```
app/
  config.py, db.py, models.py, auth.py
  ingestion/   to_markdown.py, md_chunker.py
  rag/         embeddings.py, vectorstore.py, bm25.py, hybrid.py, reranker.py,
               retriever.py, rewrite.py, prompt.py, generator.py
  api/         main.py, routes_auth.py, routes_admin.py, routes_chat.py
frontend/      admin_app.py, chat_app.py, api_client.py, styles.py
eval/          golden sets, run_eval.py, run_gen_eval.py, faithfulness.py,
               sweep_hybrid.py, rerank_experiment.py, chunk_experiment.py, results/
experiments/   embedding demos, rewrite eval, sample corpus generators
scripts/       create_user.py, ingest_dir.py, reindex_all.py
requirements.txt (runtime, pinned), requirements-dev.txt, .env.example
samples/       fictional test corpus and distractors
tests/         chunker, auth, config, conversion, API (fake LLM), retrieval regression
```

## Setup

Requires Python 3.12 and [Ollama](https://ollama.com).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt     # runtime + tests/evaluation (requirements.txt is runtime only)

ollama pull llama3.2:3b
ollama pull nomic-embed-text
```

The first run also downloads a tokenizer and the 80 MB reranker from Hugging Face.

## Run

```powershell
python -m scripts.create_user admin admin        # asks for a password
uvicorn app.api.main:app --port 8000             # backend
streamlit run frontend/admin_app.py              # admin portal: upload documents
streamlit run frontend/chat_app.py               # user portal: chat
```

To load a folder of documents without the portal: `python -m scripts.ingest_dir samples/corpus`. After changing the chunker, rebuild the index with `python -m scripts.reindex_all`. The frontends find the backend through the `API_URL` environment variable (default `http://localhost:8000`).

## Tests and evaluation

```powershell
python -m pytest tests -v                        # 55 tests, about 45 s (retrieval test needs Ollama running)
python -m eval.run_eval --mode rerank            # retrieval metrics (modes: vector, bm25, hybrid, rerank)
python -m eval.run_eval --qa eval/qa_lexical.json --mode rerank
python -m eval.run_gen_eval --out eval/results/gen_new.json   # generation eval (slow on CPU)
python -m eval.rejudge eval/results/gen_new.json eval/results/gen_new_regraded.json
python -m eval.judge_agreement eval/results/gen_new_regraded.json faithful_numbers
python -m eval.sweep_hybrid                      # BM25 weight and gate sweep
python -m eval.rerank_experiment                 # compare rerankers
python -m eval.chunk_experiment                  # chunk size variants (temporary index)
python -m eval.run_gen_eval --k 6 --out eval/results/gen_topk6.json            # top-k run
python -m eval.rejudge eval/results/gen_topk6.json eval/results/gen_topk6_regraded.json 6
```

- Unit and API tests use a temporary database and fakes for Ollama and Chroma, so they never touch your data. The retrieval regression test is the exception: it runs the real pipeline against the real index and fails if hit@3, hit@5 or MRR drop below set floors on either question set.
- The API tests cover login and roles, upload (including duplicates, replacement and failed conversions), delete, and streamed chat with saved history, follow-up rewriting and per-user session privacy.

## Status

- [x] Ingestion: markitdown conversion, heading-aware chunker, ChromaDB indexing
- [x] Retrieval and generation with citations
- [x] FastAPI backend: JWT auth, admin upload/list/delete with duplicate handling, SSE chat, saved history
- [x] Streamlit admin portal and user chat portal
- [x] Conversation-aware query rewriting
- [x] Hybrid search (BM25 + vector) and cross-encoder reranking
- [x] Evaluation: golden sets, retrieval metrics, generation metrics, hand-labeled faithfulness, regression test
- [x] Tests and results write-up
- [ ] Metadata filters
- [x] One-variable experiments on chunk size and top-k
- [ ] One-variable experiments on overlap and model size
- [ ] Portal screenshots
- [ ] Docker / compose (optional)

## Possible extensions

- A larger generator model (the clearest way to improve answers)
- WebSocket chat with cancel-mid-stream
- A held-out question set to check that tuned settings generalize
