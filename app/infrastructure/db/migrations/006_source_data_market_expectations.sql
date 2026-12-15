-- Allow 'market_expectations' source records (analyst, options, short-interest
-- snapshots). SQLite cannot alter a CHECK constraint, so the table is rebuilt.
CREATE TABLE source_data_record_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset TEXT NOT NULL,
    issuer_cik TEXT,
    source TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (
        kind IN (
            'quote',
            'daily_history',
            'earnings_date',
            'company_facts',
            'market_expectations'
        )
    ),
    observed_at_utc TEXT NOT NULL,
    retrieved_at_utc TEXT NOT NULL,
    payload_version TEXT NOT NULL,
    source_version TEXT,
    payload_json TEXT NOT NULL
);

INSERT INTO source_data_record_new
SELECT id, asset, issuer_cik, source, kind, observed_at_utc, retrieved_at_utc,
       payload_version, source_version, payload_json
FROM source_data_record;

DROP TABLE source_data_record;
ALTER TABLE source_data_record_new RENAME TO source_data_record;

CREATE INDEX ix_source_data_record_lookup
    ON source_data_record (asset, kind, observed_at_utc DESC);

CREATE TRIGGER source_data_record_immutable
BEFORE UPDATE ON source_data_record
BEGIN
    SELECT RAISE(ABORT, 'Source data records are immutable');
END;
