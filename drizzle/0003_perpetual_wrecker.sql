CREATE TABLE `behavior_state` (
	`actor_hash` text PRIMARY KEY NOT NULL,
	`changed_at` integer NOT NULL,
	`context_hash` text NOT NULL,
	`changelog_hash` text NOT NULL,
	`context_verified` integer DEFAULT 0 NOT NULL,
	`changelog_verified` integer DEFAULT 0 NOT NULL,
	`paused` integer DEFAULT 0 NOT NULL
);
--> statement-breakpoint
CREATE TABLE `control_audit` (
	`event_id` text PRIMARY KEY NOT NULL,
	`actor_hash` text NOT NULL,
	`job_id` text NOT NULL,
	`event` text NOT NULL,
	`at` integer NOT NULL
);
--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `requires_approval` integer DEFAULT 1 NOT NULL;--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `owner_approved_at` integer;--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `approval_override` integer DEFAULT 0 NOT NULL;--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `is_doc_repair` integer DEFAULT 0 NOT NULL;--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `requested_at` integer;--> statement-breakpoint
ALTER TABLE `control_jobs` ADD `check_status` text;