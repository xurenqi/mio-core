CREATE TABLE `temporary_grants` (
	`actor_hash` text PRIMARY KEY NOT NULL,
	`grant_id` text NOT NULL,
	`policy_sha256` text NOT NULL,
	`issued_at` integer NOT NULL,
	`expires_at` integer NOT NULL
);
--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `temporary_grant_id` text;