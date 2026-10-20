import { sqliteTable, text, integer, uniqueIndex } from "drizzle-orm/sqlite-core";
export const latestSnapshots = sqliteTable("latest_snapshots", {
  serverId: text("server_id").primaryKey(),
  snapshotJson: text("snapshot_json").notNull(),
  collectedAt: text("collected_at").notNull(),
  receivedAt: integer("received_at").notNull(),
});
export const controlJobs = sqliteTable('control_jobs', {
  jobId:text('job_id').primaryKey(),actorHash:text('actor_hash').notNull(),requestKey:text('request_key').notNull(),
  operation:text('operation').notNull(),payloadJson:text('payload_json').notNull(),payloadSha256:text('payload_sha256').notNull(),
  status:text('status').notNull(),createdAt:integer('created_at').notNull(),expiresAt:integer('expires_at').notNull(),
  leaseToken:text('lease_token'),resultJson:text('result_json'),finishedAt:integer('finished_at'),
  rulesGrantHash:text('rules_grant_hash'),
  requiresApproval:integer('requires_approval').notNull().default(1),
  ownerApprovedAt:integer('owner_approved_at'),approvalOverride:integer('approval_override').notNull().default(0),
  isDocRepair:integer('is_doc_repair').notNull().default(0),requestedAt:integer('requested_at'),
  checkStatus:text('check_status'),
  approvalDescription:text('approval_description'),
  temporaryGrantId:text('temporary_grant_id'),
},(table)=>[uniqueIndex('control_actor_request').on(table.actorHash,table.requestKey)]);
export const rulesSessions = sqliteTable('rules_sessions', {
  readingHash:text('reading_hash').primaryKey(),actorHash:text('actor_hash').notNull(),
  policySha256:text('policy_sha256').notNull(),issuedAt:integer('issued_at').notNull(),
  expiresAt:integer('expires_at').notNull(),acceptedAt:integer('accepted_at'),grantHash:text('grant_hash'),
},table=>[uniqueIndex('rules_grant_unique').on(table.grantHash)]);
export const behaviorState=sqliteTable('behavior_state',{
  actorHash:text('actor_hash').primaryKey(),changedAt:integer('changed_at').notNull(),
  contextHash:text('context_hash').notNull(),changelogHash:text('changelog_hash').notNull(),
  contextVerified:integer('context_verified').notNull().default(0),changelogVerified:integer('changelog_verified').notNull().default(0),
  paused:integer('paused').notNull().default(0),
});
export const controlAudit=sqliteTable('control_audit',{
  eventId:text('event_id').primaryKey(),actorHash:text('actor_hash').notNull(),jobId:text('job_id').notNull(),
  event:text('event').notNull(),at:integer('at').notNull(),
});
export const temporaryGrants=sqliteTable('temporary_grants',{
  actorHash:text('actor_hash').primaryKey(),grantId:text('grant_id').notNull(),
  policySha256:text('policy_sha256').notNull(),issuedAt:integer('issued_at').notNull(),
  expiresAt:integer('expires_at').notNull(),
});
