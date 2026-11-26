CREATE TABLE yuexi_pilot_requests (
 owner TEXT NOT NULL, request_key TEXT NOT NULL, original_json TEXT NOT NULL,
 body_sha256 TEXT NOT NULL, nonce TEXT NOT NULL UNIQUE,
 grant_revision INTEGER NOT NULL, expires INTEGER NOT NULL,
 state TEXT NOT NULL, preparation_json TEXT, commit_json TEXT, result_json TEXT,
 PRIMARY KEY(owner,request_key)
);
