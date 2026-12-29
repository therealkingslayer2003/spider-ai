-- Append-only normalized source data (market data, SEC Company Facts).
-- Rows are immutable; reuse is decided in code against the research as_of.
CREATE TABLE source_data_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset TEXT NOT NULL,
    issuer_cik TEXT,
    source TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (
        kind IN ('quote', 'daily_history', 'earnings_date', 'company_facts')
    ),
    observed_at_utc TEXT NOT NULL,
    retrieved_at_utc TEXT NOT NULL,
    payload_version TEXT NOT NULL,
    source_version TEXT,
    payload_json TEXT NOT NULL
);

CREATE INDEX ix_source_data_record_lookup
    ON source_data_record (asset, kind, observed_at_utc DESC);

CREATE TRIGGER source_data_record_immutable
BEFORE UPDATE ON source_data_record
BEGIN
    SELECT RAISE(ABORT, 'Source data records are immutable');
END;
