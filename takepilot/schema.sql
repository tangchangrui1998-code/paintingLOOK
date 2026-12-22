CREATE TABLE IF NOT EXISTS requests (
 email TEXT PRIMARY KEY NOT NULL,
 token TEXT UNIQUE NOT NULL,
 channel TEXT NOT NULL,
 size TEXT NOT NULL,
 problem TEXT NOT NULL,
 intent TEXT NOT NULL,
 trial INTEGER NOT NULL,
 consent_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE INDEX IF NOT EXISTS request_age ON requests(consent_at);
CREATE TABLE IF NOT EXISTS events (
 session TEXT NOT NULL,
 event TEXT NOT NULL,
 channel TEXT NOT NULL,
 created INTEGER NOT NULL DEFAULT (unixepoch()),
 PRIMARY KEY(session,event)
);
CREATE INDEX IF NOT EXISTS event_age ON events(created);
