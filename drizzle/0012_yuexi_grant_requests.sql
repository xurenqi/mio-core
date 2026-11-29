CREATE TABLE yuexi_grant_requests (
  owner TEXT NOT NULL,
  request_key TEXT NOT NULL,
  enabled INTEGER NOT NULL,
  limited INTEGER NOT NULL,
  minutes INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  PRIMARY KEY(owner,request_key)
);
--> statement-breakpoint
CREATE TRIGGER yuexi_apply_grant_request AFTER INSERT ON yuexi_grant_requests
BEGIN
  INSERT INTO yuexi_grants(owner,enabled,limited,minutes,expires,preference_limited,revision)
  VALUES(NEW.owner,NEW.enabled,NEW.limited,NEW.minutes,NEW.expires,NEW.limited,0)
  ON CONFLICT(owner) DO UPDATE SET enabled=excluded.enabled,limited=excluded.limited,
    minutes=excluded.minutes,expires=excluded.expires,preference_limited=excluded.limited,
    revision=yuexi_grants.revision+1;
END;
