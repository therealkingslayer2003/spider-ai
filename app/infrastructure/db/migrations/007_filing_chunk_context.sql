-- Search context written for a chunk: who, which filing, which period, what about.
-- Kept apart from the chunk because it is not filing text. There is no foreign key:
-- contexts are saved as they are written, before the chunks are published, so an
-- interrupted run resumes where it stopped.
CREATE TABLE filing_chunk_context (
    chunk_id TEXT NOT NULL,
    context_version TEXT NOT NULL,
    context TEXT NOT NULL,
    PRIMARY KEY (chunk_id, context_version)
);
