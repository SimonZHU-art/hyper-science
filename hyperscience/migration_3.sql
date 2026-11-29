CREATE TABLE discovery_runs (
    run_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL,
    frame_version INTEGER NOT NULL,
    request_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (topic_id, frame_version) REFERENCES frames(topic_id, version)
);
CREATE TABLE discovery_events (
    run_id TEXT NOT NULL REFERENCES discovery_runs(run_id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    action TEXT NOT NULL,
    state_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, revision)
);
CREATE TABLE discovery_batches (
    run_id TEXT NOT NULL REFERENCES discovery_runs(run_id),
    batch_number INTEGER NOT NULL CHECK (batch_number > 0),
    payload_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, batch_number)
);
CREATE TRIGGER discovery_runs_no_update BEFORE UPDATE ON discovery_runs BEGIN SELECT RAISE(ABORT, 'Discovery scope is immutable'); END;
CREATE TRIGGER discovery_runs_no_delete BEFORE DELETE ON discovery_runs BEGIN SELECT RAISE(ABORT, 'Discovery scope is immutable'); END;
CREATE TRIGGER discovery_events_no_update BEFORE UPDATE ON discovery_events BEGIN SELECT RAISE(ABORT, 'Discovery history is immutable'); END;
CREATE TRIGGER discovery_events_no_delete BEFORE DELETE ON discovery_events BEGIN SELECT RAISE(ABORT, 'Discovery history is immutable'); END;
CREATE TRIGGER discovery_batches_no_update BEFORE UPDATE ON discovery_batches BEGIN SELECT RAISE(ABORT, 'Discovery batches are immutable'); END;
CREATE TRIGGER discovery_batches_no_delete BEFORE DELETE ON discovery_batches BEGIN SELECT RAISE(ABORT, 'Discovery batches are immutable'); END;
PRAGMA user_version = 3;
