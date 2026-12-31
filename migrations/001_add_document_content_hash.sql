BEGIN;

ALTER TABLE documents
ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64);

CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_content_hash
ON documents (content_hash);

COMMIT;
