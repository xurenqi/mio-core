CREATE TABLE `control_jobs` (
	`job_id` text PRIMARY KEY NOT NULL,
	`actor_hash` text NOT NULL,
	`request_key` text NOT NULL,
	`operation` text NOT NULL,
	`payload_json` text NOT NULL,
	`payload_sha256` text NOT NULL,
	`status` text NOT NULL,
	`created_at` integer NOT NULL,
	`expires_at` integer NOT NULL,
	`lease_token` text,
	`result_json` text,
	`finished_at` integer
);
--> statement-breakpoint
CREATE UNIQUE INDEX `control_actor_request` ON `control_jobs` (`actor_hash`,`request_key`);