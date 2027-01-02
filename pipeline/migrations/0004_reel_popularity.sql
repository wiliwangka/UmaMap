-- What YouTube and Instagram say about a reel. Used only to order the reels of a place, and deleted after 30 days.
CREATE TABLE reel_popularity (
  url TEXT PRIMARY KEY,
  views INTEGER,
  likes INTEGER,
  checked_at TEXT NOT NULL
);

-- When each Instagram account was last asked about, so that a run goes on with whoever waited longest.
CREATE TABLE instagram_tries (
  username TEXT PRIMARY KEY,
  tried_at TEXT NOT NULL
);
