ALTER TABLE yuexi_grants ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;
CREATE TABLE yuexi_dispatch (
  nonce TEXT PRIMARY KEY,
  owner TEXT NOT NULL,
  request_key TEXT NOT NULL,
  envelope_sha256 TEXT NOT NULL,
  grant_revision INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  consumed INTEGER NOT NULL DEFAULT 0
);
