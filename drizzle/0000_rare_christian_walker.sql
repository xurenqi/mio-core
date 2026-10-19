CREATE TABLE `latest_snapshots` (
	`server_id` text PRIMARY KEY NOT NULL,
	`snapshot_json` text NOT NULL,
	`collected_at` text NOT NULL,
	`received_at` integer NOT NULL
);
