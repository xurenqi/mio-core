import { sqliteTable, text, integer } from "drizzle-orm/sqlite-core";
export const latestSnapshots = sqliteTable("latest_snapshots", {
  serverId: text("server_id").primaryKey(),
  snapshotJson: text("snapshot_json").notNull(),
  collectedAt: text("collected_at").notNull(),
  receivedAt: integer("received_at").notNull(),
});
