# PalmMind AI — Document Ingestion & Conversational RAG Backend

A modular backend implementation for the PalmMind AI hiring task. It exposes two primary REST APIs:

1. **Document Ingestion** — upload PDF/TXT files, extract text, choose a chunking strategy, create embeddings, index chunks in Qdrant, and persist document/chunk metadata in PostgreSQL.
2. **Conversational RAG** — retrieve relevant chunks, assemble a custom prompt (without `RetrievalQAChain`), generate an answer with an OpenAI-compatible LLM, and maintain multi-turn conversation state in Redis. The same conversation endpoint can collect interview details through LLM-assisted extraction and persist an interview request in PostgreSQL.

There is no frontend/UI. The HTTP API is documented by Swagger at `/docs`.

## 1. Architecture

```text
                   POST /api/v1/documents
                              |
                              v
                      FastAPI / Router
                              |
                PDF/TXT extraction (pypdf)
                              |
                  Selectable chunking layer
                     /              \
              fixed_size           recursive
                     \              /
                              |
                     FastEmbed embeddings
                              |
                       Qdrant vector DB
                              |
               PostgreSQL document + chunk metadata

                    POST /api/v1/chat
                              |
                              v
                     FastAPI / Router
                              |
                    Redis chat history
                              |
                    Booking intent / RAG
                      /              \
           LLM field extraction       Query embedding
                      |                    |
            Validate required fields   Qdrant top-k search
                      |                    |
             PostgreSQL booking       Context construction
                      |                    |
             Ask missing fields       Custom RAG prompt
                                           |
                                   OpenAI-compatible LLM
                                           |
                                     Redis chat history
```

### Technology choices

| Concern | Implementation | Reason |
|---|---|---|
| API | FastAPI + Pydantic v2 | Typed request/response schemas and automatic OpenAPI docs |
| PDF/TXT parsing | pypdf + UTF-8 text decoding | Direct extraction without a UI or OCR dependency |
| Chunking | Fixed-size + recursive separator-based | Provides a measurable selectable comparison |
| Embeddings | FastEmbed, `BAAI/bge-small-en-v1.5` | Local CPU embeddings; 384 dimensions |
| Vector database | Qdrant | Dedicated vector storage and similarity search |
| Metadata and bookings | PostgreSQL + SQLAlchemy 2 | Durable relational persistence |
| Conversation memory | Redis lists + TTL | Fast multi-turn context with automatic expiry |
| Generation / extraction | OpenAI-compatible Chat Completions API | Supports OpenAI or compatible providers such as Groq |

No FAISS, Chroma, or `RetrievalQAChain` is used. Retrieval, context assembly, prompting, generation, and source formatting are implemented explicitly in `app/services/rag_service.py`.

## 2. Project structure

```text
app/
  api/
    dependencies.py
    routes/
      documents.py          # POST /api/v1/documents
      chat.py               # POST /api/v1/chat
  core/
    config.py               # Typed environment configuration
    container.py            # Service construction
  db/
    base.py
    models.py               # Documents, chunks, interview bookings
    session.py
  schemas/
    documents.py
    chat.py
    booking.py
  services/
    booking_service.py      # Field validation + persistence
    chunking.py             # Two chunking strategies
    document_processor.py   # PDF/TXT extraction
    embedding_service.py    # FastEmbed
    llm_service.py          # LLM generation + booking extraction
    memory_service.py       # Redis chat history + pending booking state
    rag_service.py          # Custom retrieval-augmented generation
    vector_store.py         # Qdrant adapter
tests/
Dockerfile
docker-compose.yml
requirements.txt
requirements-dev.txt
.env.example
```

## 3. Run locally with Docker Compose (recommended)

### Prerequisites

- Docker Desktop with Docker Compose enabled
- An API key for an OpenAI-compatible LLM provider (Groq is used as the example)
- Python 3.11+ only if running tests or the API outside Docker

### Setup

```bash
# 1. Move into the project directory
cd palmmind-rag-backend

# 2. Create your local environment file
cp .env.example .env

# 3. Edit .env and set your LLM provider key
# LLM_API_KEY=your_provider_api_key

# 4. Start API, PostgreSQL, Redis, and Qdrant
docker compose up --build
```

The first embedding operation downloads the FastEmbed model. The first startup may therefore take longer than later starts. API docs are available at:

- Swagger UI: http://localhost:8000/docs
- OpenAPI schema: http://localhost:8000/openapi.json
- Health: http://localhost:8000/health
- Qdrant dashboard/API: http://localhost:6333/dashboard

Stop services with `docker compose down`. Persistent database/vector data remains in Docker volumes. To delete all local data as well, use `docker compose down -v`.

### Run without Docker (optional)

You must provide reachable PostgreSQL, Redis, and Qdrant instances, then:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements-dev.txt
cp .env.example .env
# Edit DATABASE_URL, REDIS_URL, QDRANT_URL, and LLM_API_KEY.
uvicorn app.main:app --reload
```

SQLite can be used for quick local experimentation by setting `DATABASE_URL=sqlite:///./palmmind.db`; the supplied Docker deployment uses PostgreSQL.

## 4. API 1 — Document ingestion

**Endpoint:** `POST /api/v1/documents`

**Content type:** `multipart/form-data`

| Parameter | Type | Required | Description |
|---|---|---:|---|
| `file` | PDF or TXT file | Yes | File to ingest; maximum size is configured by `MAX_UPLOAD_SIZE_MB` |
| `strategy` | Query string | No | `fixed_size` or `recursive`; defaults to `recursive` |

Example using cURL:

```bash
curl -X POST "http://localhost:8000/api/v1/documents?strategy=recursive" \
  -H "accept: application/json" \
  -F "file=@./examples/sample_candidate_handbook.txt"
```

A fictional test file is included at `examples/sample_candidate_handbook.txt` so you can
smoke-test ingestion without using any real candidate or company information.

Example response:

```json
{
  "document_id": "c6d90fa1-94d5-44e6-a25c-7d5b00bb9185",
  "filename": "sample.pdf",
  "chunking_strategy": "recursive",
  "chunks_created": 12,
  "message": "Document extracted, chunked, embedded, and indexed successfully."
}
```

### Duplicate upload protection

Every uploaded document is fingerprinted using SHA-256 before ingestion.

- A new document is accepted and processed normally.
- An identical document is rejected with HTTP `409 Conflict`.
- Duplicate detection is based on file content, not filename. Renaming an identical file does not bypass detection.
- The SHA-256 hash is stored in PostgreSQL with a unique index.

Example duplicate response:

```json
{
  "detail": "This exact document has already been uploaded."
}
```

To compare the two chunking strategies, use two different test documents with different contents. Uploading identical content a second time will be rejected, regardless of the selected strategy.

### Chunking methods

- **`fixed_size`**: character windows bounded by `CHUNK_SIZE`, with `CHUNK_OVERLAP` characters carried between neighbouring chunks. It is predictable and easy to benchmark.
- **`recursive`**: attempts paragraph, newline, sentence, punctuation, and word boundaries before falling back to character splitting. It aims to retain readable semantic units while respecting the configured maximum size.

Both methods validate that overlap is smaller than chunk size. The chosen strategy and chunk count are stored in PostgreSQL; chunk text and vector identifiers are also persisted for traceability.

## 5. API 2 — Conversational RAG + interview booking

**Endpoint:** `POST /api/v1/chat`

**Content type:** `application/json`

Request:

```json
{
  "session_id": "candidate-session-001",
  "message": "What are the main responsibilities described in the uploaded policy?",
  "top_k": 5
}
```

`session_id` is optional. When omitted, the API creates a UUID. Reuse the same session ID for follow-up questions so Redis can retrieve previous messages.

Example RAG response:

```json
{
  "session_id": "candidate-session-001",
  "answer": "The document lists three main responsibilities: ... [1]",
  "sources": [
    {
      "document_id": "c6d90fa1-94d5-44e6-a25c-7d5b00bb9185",
      "filename": "sample.pdf",
      "chunk_index": 3,
      "score": 0.82,
      "text_excerpt": "..."
    }
  ],
  "booking_status": null,
  "booking_id": null,
  "missing_booking_fields": []
}
```

### Multi-turn example

First request:

```json
{
  "session_id": "candidate-session-001",
  "message": "Can you schedule an interview for me?"
}
```

The backend uses the LLM to extract details already provided. If information is missing, it keeps collected fields in Redis and asks for the remaining values.

Follow-up requests reuse the same session ID, for example:

```json
{
  "session_id": "candidate-session-001",
  "message": "My name is Asha Rai."
}
```

```json
{
  "session_id": "candidate-session-001",
  "message": "asha@example.com, 2027-01-05, 14:30 Nepal time."
}
```

The API will return the fields still missing, or persist the completed request in PostgreSQL. Booking dates and times are stored with the configured timezone (`Asia/Kathmandu` by default).

Example completed booking response:

```json
{
  "session_id": "candidate-session-001",
  "answer": "Your interview request has been saved. Reference ID: ... The request is recorded as pending; the hiring team still needs to confirm availability.",
  "sources": [],
  "booking_status": "requested",
  "booking_id": "...",
  "missing_booking_fields": []
}
```

**Important:** This implementation records an interview *request*. It does not have access to a recruiter's calendar and therefore does not falsely claim that an interview slot is confirmed.

### RAG pipeline (custom implementation)

1. Read Redis history for the supplied session ID.
2. Convert the latest user message into a query embedding.
3. Search Qdrant for the top-k most similar chunks.
4. Build a labelled context block from retrieved text and metadata.
5. Construct the LLM messages explicitly: system instructions, bounded history, and the current question.
6. Ask the model to answer from retrieved context and cite labels such as `[1]`.
7. Store the user and assistant messages in Redis with a configurable TTL.
8. Return the response and source metadata to the caller.

The LLM is instructed to state when the uploaded documents do not contain enough evidence rather than inventing an answer.

## 6. Configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `LLM_API_KEY` | Empty | Required for chat and booking extraction |
| `LLM_BASE_URL` | Groq-compatible endpoint | OpenAI-compatible provider URL |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | Chat and extraction model |
| `DATABASE_URL` | SQLite in app config; PostgreSQL in Compose | SQL database connection |
| `REDIS_URL` | `redis://localhost:6379/0` | Conversation memory connection |
| `REDIS_CHAT_TTL_SECONDS` | `86400` | History and pending booking TTL |
| `QDRANT_URL` | `http://localhost:6333` | Qdrant endpoint |
| `QDRANT_COLLECTION` | `palmmind_documents` | Vector collection name |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | FastEmbed model name |
| `EMBEDDING_DIMENSION` | `384` | Must match the selected embedding model |
| `CHUNK_SIZE` | `1000` | Maximum target chunk length in characters |
| `CHUNK_OVERLAP` | `150` | Neighbouring chunk overlap in characters |
| `DEFAULT_TOP_K` | `5` | Number of chunks retrieved by default |
| `MAX_UPLOAD_SIZE_MB` | `20` | Maximum accepted file size |
| `TIMEZONE` | `Asia/Kathmandu` | Timezone used for interpreting and storing interview requests |

For a different OpenAI-compatible provider, update `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`. The embedding model is local and does not require an LLM provider key.

## 7. Tests and code quality

Run:

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

Unit tests cover both chunking strategies, input validation, basic PDF/TXT extraction behavior, and booking-field merging/validation. Integration testing requires live PostgreSQL, Redis, Qdrant, and an LLM API key.

## 8. Engineering notes and production hardening

- Upload size and extension are checked before extraction. Scanned/image-only PDFs are rejected with a clear message; OCR is intentionally outside the requested scope.
- SQL records include source document details, chunk text, chunk indexes, and Qdrant point IDs. Qdrant payloads include document ID, filename, chunk index, and text.
- The Redis history is bounded and expires automatically. Pending booking details use a separate expiring Redis key.
- The booking flow validates email/date/time, accepts common 12-hour time formats, and rejects past date/time selections. The final status is `requested`, not `confirmed`.
- The API does not expose credentials or raw infrastructure configuration in responses.
- For a production deployment, add authentication/authorization, per-user quotas, malware scanning, structured audit logs, HTTPS, secrets management, migrations (Alembic), background ingestion jobs, retry/reconciliation for SQL–Qdrant partial failures, and observability/metrics.
- The current SQL/Qdrant ingestion is synchronous to keep the take-home implementation easy to run and review. A high-volume deployment should move extraction and embedding to a worker queue.

## 9. Provider references

The example configuration uses Groq's OpenAI-compatible endpoint. Confirm the provider's
currently enabled model IDs before deployment:

- https://console.groq.com/docs/openai
- https://console.groq.com/docs/models

The configured `llama-3.3-70b-versatile` model is listed as a production model and supports
JSON mode in Groq's model/tool-use documentation at the time this example was prepared.

## 10. GitHub submission

Create a new public repository, for example `palmmind-rag-backend`, then run these commands from this project folder:

```bash
git init
git add .
git commit -m "Build PalmMind document ingestion and conversational RAG APIs"
git branch -M main
git remote add origin https://github.com/<your-github-username>/palmmind-rag-backend.git
git push -u origin main
```

Do **not** commit `.env` or any API key. Commit `.env.example` instead. Before submission, run the tests, confirm Docker Compose starts successfully, upload a sample PDF/TXT, and run a multi-turn chat/booking flow from `/docs`.
