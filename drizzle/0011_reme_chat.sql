CREATE TABLE yuexi_chat_runs (
 owner TEXT NOT NULL, request_key TEXT NOT NULL, conversation TEXT NOT NULL,
 digest TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL,
 task_id TEXT, result_json TEXT, PRIMARY KEY(owner,request_key)
);
CREATE INDEX yuexi_chat_conversation ON yuexi_chat_runs(owner,conversation);
