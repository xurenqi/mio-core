CREATE TABLE reme_tasks (
 owner TEXT NOT NULL, request_key TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
 question TEXT NOT NULL, scope TEXT NOT NULL, epoch INTEGER NOT NULL,
 job_id TEXT, state TEXT NOT NULL, receipt_json TEXT,
 PRIMARY KEY(owner,request_key), UNIQUE(owner,job_id)
);
CREATE TABLE reme_runs (
 owner TEXT NOT NULL, request_key TEXT NOT NULL, job_id TEXT NOT NULL,
 payload_sha256 TEXT NOT NULL, epoch INTEGER NOT NULL, nonce TEXT NOT NULL UNIQUE,
 state TEXT NOT NULL, preparation_json TEXT, receipt_json TEXT,
 PRIMARY KEY(owner,request_key)
);
CREATE TABLE reme_revocations (
 owner TEXT PRIMARY KEY, epoch INTEGER NOT NULL, delivered INTEGER NOT NULL DEFAULT 0
);
