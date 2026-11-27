BEGIN IMMEDIATE;

CREATE TABLE topics (
    topic_id TEXT PRIMARY KEY,
    frame_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    original_question TEXT NOT NULL,
    brief_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE frame_drafts (
    topic_id TEXT PRIMARY KEY REFERENCES topics(topic_id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    frame_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE frames (
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    version INTEGER NOT NULL CHECK (version > 0),
    draft_revision INTEGER NOT NULL,
    frame_json TEXT NOT NULL,
    brief_json TEXT NOT NULL,
    confirmed_by TEXT NOT NULL,
    confirmed_at TEXT NOT NULL,
    PRIMARY KEY (topic_id, version),
    UNIQUE (topic_id, draft_revision)
);
CREATE TABLE sources (
    source_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    external_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (topic_id, external_id),
    UNIQUE (topic_id, source_id)
);
CREATE TABLE source_versions (
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    version INTEGER NOT NULL CHECK (version > 0),
    payload_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (source_id, version)
);
CREATE TABLE frame_sources (
    topic_id TEXT NOT NULL,
    frame_version INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    source_version INTEGER NOT NULL,
    PRIMARY KEY (topic_id, frame_version, source_id),
    FOREIGN KEY (topic_id, frame_version) REFERENCES frames(topic_id, version),
    FOREIGN KEY (topic_id, source_id) REFERENCES sources(topic_id, source_id),
    FOREIGN KEY (source_id, source_version) REFERENCES source_versions(source_id, version)
);

CREATE TRIGGER original_question_immutable BEFORE UPDATE OF original_question ON topics
BEGIN SELECT RAISE(ABORT, 'Original question is immutable'); END;
CREATE TRIGGER topic_frame_identity_immutable BEFORE UPDATE OF frame_id ON topics
BEGIN SELECT RAISE(ABORT, 'Frame identity is immutable'); END;
CREATE TRIGGER frames_no_update BEFORE UPDATE ON frames
BEGIN SELECT RAISE(ABORT, 'Confirmed frames are immutable'); END;
CREATE TRIGGER frames_no_delete BEFORE DELETE ON frames
BEGIN SELECT RAISE(ABORT, 'Confirmed frames are immutable'); END;
CREATE TRIGGER sources_no_update BEFORE UPDATE ON sources
BEGIN SELECT RAISE(ABORT, 'Source identities are immutable'); END;
CREATE TRIGGER sources_no_delete BEFORE DELETE ON sources
BEGIN SELECT RAISE(ABORT, 'Source identities are immutable'); END;
CREATE TRIGGER source_versions_no_update BEFORE UPDATE ON source_versions
BEGIN SELECT RAISE(ABORT, 'Source versions are immutable'); END;
CREATE TRIGGER source_versions_no_delete BEFORE DELETE ON source_versions
BEGIN SELECT RAISE(ABORT, 'Source versions are immutable'); END;
CREATE TRIGGER frame_sources_no_update BEFORE UPDATE ON frame_sources
BEGIN SELECT RAISE(ABORT, 'Frame source references are immutable'); END;
CREATE TRIGGER frame_sources_no_delete BEFORE DELETE ON frame_sources
BEGIN SELECT RAISE(ABORT, 'Frame source references are immutable'); END;

PRAGMA user_version = 1;
COMMIT;
