declare namespace Cloudflare {
  interface Env {
    DB?: D1Database;
    BUCKET?: R2Bucket;
    MIO_STARPORT_UPLOAD_SECRET?: string;
    MIO_INGEST_SECRET?: string;
    MIO_CONTROL_SECRET?: string;
    MIO_SCHEMATIC_AGENT_SECRET?: string;
    TENCENT_CONTROL_SECRET?: string;
    TENCENT_CONNECTION_MODE?: string;
    TENCENT_POLICY_REVISION?: string;
    MIO_CONTROL_OWNER_EMAIL?: string;
  }
}
