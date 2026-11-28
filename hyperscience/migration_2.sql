CREATE TABLE mechanisms (
    native_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    source_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (native_id, source_id),
    FOREIGN KEY (topic_id, source_id) REFERENCES sources(topic_id, source_id)
);
CREATE TABLE mechanism_versions (
    native_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version > 0),
    source_id TEXT NOT NULL,
    source_version INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('proposed', 'verified', 'retired')),
    action TEXT NOT NULL CHECK (action IN ('extract', 'revise', 'verify', 'retire')),
    payload_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (native_id, version),
    FOREIGN KEY (native_id, source_id) REFERENCES mechanisms(native_id, source_id),
    FOREIGN KEY (source_id, source_version) REFERENCES source_versions(source_id, version)
);
CREATE TRIGGER mechanisms_no_update BEFORE UPDATE ON mechanisms
BEGIN SELECT RAISE(ABORT, 'Mechanism identities are immutable'); END;
CREATE TRIGGER mechanisms_no_delete BEFORE DELETE ON mechanisms
BEGIN SELECT RAISE(ABORT, 'Mechanism identities are immutable'); END;
CREATE TRIGGER mechanism_versions_no_update BEFORE UPDATE ON mechanism_versions
BEGIN SELECT RAISE(ABORT, 'Mechanism versions are immutable'); END;
CREATE TRIGGER mechanism_versions_no_delete BEFORE DELETE ON mechanism_versions
BEGIN SELECT RAISE(ABORT, 'Mechanism versions are immutable'); END;
PRAGMA user_version = 2;
