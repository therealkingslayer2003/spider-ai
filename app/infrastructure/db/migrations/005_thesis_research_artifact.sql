-- One validated Thesis response per research run, with its run metadata.
-- LangGraph checkpoints (recovery data) are stored separately, if at all.
CREATE TABLE thesis_research_artifact (
    research_artifact_id INTEGER PRIMARY KEY,
    research_id TEXT NOT NULL UNIQUE,
    corpus_id TEXT,
    valuation_policy_version TEXT NOT NULL,
    prompt_versions_json TEXT NOT NULL,
    dropped_claims_json TEXT NOT NULL,
    output_json TEXT NOT NULL,
    CONSTRAINT fk_thesis_research_artifact_parent
        FOREIGN KEY (research_artifact_id)
        REFERENCES research_artifact (id)
        ON DELETE RESTRICT
);
