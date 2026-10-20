CREATE TABLE `rules_sessions` (
	`reading_hash` text PRIMARY KEY NOT NULL,
	`actor_hash` text NOT NULL,
	`policy_sha256` text NOT NULL,
	`issued_at` integer NOT NULL,
	`expires_at` integer NOT NULL,
	`accepted_at` integer,
	`grant_hash` text
);
--> statement-breakpoint
CREATE UNIQUE INDEX `rules_grant_unique` ON `rules_sessions` (`grant_hash`);--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `rules_grant_hash` text;