# PalmMind RAG — Document Intelligence API

A modular FastAPI backend for document ingestion, vector-based retrieval, grounded conversational responses, Redis chat memory, and interview booking.

## 1. Features

- PDF and TXT document upload.
- Two selectable chunking strategies: `fixed_size` and `recursive`.
- Document embeddings using `BAAI/bge-small-en-v1.5`.
- Vector storage using Qdrant.
- Document and chunk metadata stored in PostgreSQL.
- SHA-256 content hashing to prevent duplicate uploads.
- Custom Retrieval-Augmented Generation (RAG) pipeline.
- Conversational history and pending booking state stored in Redis.
- Multi-turn interview booking that collects name, email, interview date, and interview time.
- Typed request and response schemas.
- Modular service-based architecture.

## 2. Technology stack

| Component | Technology |
|---|---|
| API | FastAPI |
| Language | Python |
| Embeddings | FastEmbed |
| Embedding model | BAAI/bge-small-en-v1.5 |
| Vector database | Qdrant |
| Relational database | PostgreSQL |
| Chat memory | Redis |
| LLM integration | OpenAI-compatible API |
| Containerization | Docker Compose |
| Testing | Pytest |
| Code quality | Ruff |

## 3. Project structure

```text
palmmind-RAG/
├── app/
│   ├── api/
│   │   └── routes/
│   │       ├── chat.py
│   │       └── documents.py
│   ├── core/
│   │   ├── config.py
│   │   └── container.py
│   ├── db/
│   │   ├── models.py
│   │   └── session.py
│   ├── schemas/
│   └── services/
│       ├── booking_service.py
│       ├── chunking.py
│       ├── embedding_service.py
│       ├── extraction.py
│       ├── llm_service.py
│       ├── rag_service.py
│       └── vector_store.py
├── examples/
│   ├── sample_candidate_handbook.txt
│   ├── test_candidate_handbook.txt
│   └── test_candidate_handbook.pdf
├── migrations/
│   └── 001_add_document_content_hash.sql
├── tests/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
└── README.md
```

## 4. Run locally with Docker Compose

### Prerequisites

- Docker Desktop or Docker Engine with Docker Compose.
- An API key from a supported OpenAI-compatible LLM provider.
- Git.

### Setup

Clone the repository and enter the project directory:

```bash
git clone https://github.com/livz03/palmmind-RAG.git
cd palmmind-RAG
```

Create the environment file:

```bash
cp .env.example .env
```

Edit `.env` locally and configure your LLM provider settings. Never commit `.env` or share API keys.

Start the services:

```bash
docker compose up --build
```

The application starts with the API, PostgreSQL, Redis, and Qdrant services.

The first embedding operation may take longer because the embedding model needs to be downloaded.

### Service endpoints

| Service | URL |
|---|---|
| Swagger UI | http://localhost:8000/docs |
| OpenAPI schema | http://localhost:8000/openapi.json |
| Health check | http://localhost:8000/health |
| Qdrant dashboard | http://localhost:6333/dashboard |

Stop the services:

```bash
docker compose down
```

To remove containers and persistent Docker volumes:

```bash
docker compose down -v
```

**Warning:** Removing volumes deletes local database and vector-store data.

## 5. Database migration — duplicate protection

The migration `migrations/001_add_document_content_hash.sql` adds a SHA-256 content hash column and a unique index to the PostgreSQL `documents` table.

### Existing database

If the database was created before duplicate protection was added, apply the migration before starting the updated API:

```bash
docker compose up -d postgres

docker compose exec -T postgres psql -U palmmind -d palmmind < migrations/001_add_document_content_hash.sql

docker compose up --build
```

The migration uses `IF NOT EXISTS`, so it can safely be applied when the column or index already exists.

### Fresh database

For a fresh database, SQLAlchemy creates the `content_hash` column from the current model during initial table creation. The migration can also be applied afterward.

**Existing records:** Documents already stored before this migration receive a `NULL` content hash. The migration does not automatically calculate hashes for historical documents.

## 6. API 1 — Document ingestion

**Endpoint**

```http
POST /api/v1/documents
```

### Request parameters

| Parameter | Type | Description |
|---|---|---|
| `file` | File | PDF or TXT document |
| `strategy` | Query parameter | `fixed_size` or `recursive` |

### Example: upload a TXT file

```bash
curl -X POST "http://localhost:8000/api/v1/documents?strategy=recursive" \
  -F "file=@examples/test_candidate_handbook.txt"
```

### Example: upload a PDF file

```bash
curl -X POST "http://localhost:8000/api/v1/documents?strategy=fixed_size" \
  -F "file=@examples/test_candidate_handbook.pdf"
```

### Ingestion workflow

1. Validate the uploaded file and size.
2. Calculate the SHA-256 content hash.
3. Check whether identical content already exists.
4. Extract text from the PDF or TXT file.
5. Split the extracted text using the selected chunking strategy.
6. Generate embeddings for the chunks.
7. Store vectors and their metadata in Qdrant.
8. Store document and chunk metadata in PostgreSQL.
9. Return the ingestion response.

### Duplicate upload protection

PalmMind RAG uses SHA-256 content hashing to prevent identical documents from being ingested more than once.

- New document content is accepted.
- Uploading identical content again returns HTTP `409 Conflict`.
- Renaming a file does not bypass duplicate detection.
- The selected chunking strategy does not bypass duplicate detection.
- The hash is stored in PostgreSQL and protected by a unique index.
- Concurrent duplicate uploads are also handled through database uniqueness protection.

Example duplicate response:

```json
{
  "detail": "This exact document has already been uploaded."
}
```

To compare chunking strategies, use different documents with different contents. Identical content is rejected even if a different strategy is selected.

## 7. API 2 — Conversational RAG and interview booking

**Endpoint**

```http
POST /api/v1/chat
```

### Example request

```json
{
  "message": "What technologies are used in the candidate handbook?",
  "top_k": 5
}
```

### Example response structure

```json
{
  "session_id": "generated-session-id",
  "answer": "The answer is based on the retrieved document content.",
  "sources": [],
  "booking_status": null,
  "booking_id": null,
  "missing_booking_fields": []
}
```

### RAG workflow

1. Receive the user's message and session ID.
2. Retrieve relevant conversation history from Redis.
3. Generate an embedding for the question.
4. Search Qdrant for relevant document chunks.
5. Build a context from the retrieved chunks.
6. Send the question and context to the configured LLM.
7. Return a grounded answer with source information.
8. Save the conversation in Redis.

The RAG pipeline is implemented directly in the application rather than using a prebuilt `RetrievalQAChain`.

### Multi-turn conversation

A client can reuse the same `session_id` in later requests to continue a conversation.

If no session ID is supplied, the API generates one and returns it.

### Interview booking

The conversational API can collect these four fields:

1. Candidate name.
2. Email address.
3. Interview date.
4. Interview time.

The booking workflow retains previously supplied information in Redis while asking for missing fields.

When all required information is available and valid, the booking is stored in PostgreSQL.

A booking with status `requested` is a recorded request, not a confirmed interview appointment.

## 8. Configuration

Copy `.env.example` to `.env` and configure the required settings.

Important configuration categories include:

- LLM API key, base URL, and model.
- PostgreSQL connection URL.
- Redis connection URL and chat-memory TTL.
- Qdrant URL and collection name.
- Embedding model and vector dimension.
- Chunk size and overlap.
- Maximum upload size.
- Booking timezone.

The default embedding model is `BAAI/bge-small-en-v1.5`, with a 384-dimensional vector representation.

Keep credentials in `.env`. Do not put real API keys in source files, README examples, Git commits, or screenshots.

## 9. Run tests and code-quality checks

Activate the virtual environment:

```bash
source .venv/bin/activate
```

Run the tests:

```bash
python -m pytest -q
```

Run Ruff:

```bash
python -m ruff check .
```

Check formatting:

```bash
python -m ruff format --check .
```

Check Python compilation:

```bash
python -m compileall app
```

Check Git whitespace errors:

```bash
git diff --check
```

## 10. Engineering notes and limitations

- Qdrant stores document vectors; PostgreSQL stores document and chunk metadata.
- Redis stores conversational history and pending interview-booking information.
- SHA-256 hashing protects against identical file-content uploads.
- Historical records created before the hash migration are not automatically fingerprinted.
- The application uses a custom RAG implementation.
- Retrieved document context is used to ground generated answers.
- Interview requests are stored as requests and are not automatically confirmed appointments.
- Production deployment should add authentication, authorization, rate limiting, monitoring, backups, and stronger operational error handling.
- For production, database schema changes should be managed through a controlled migration process.

## 11. Repository

GitHub: https://github.com/livz03/palmmind-RAG
