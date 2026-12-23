CREATE TABLE platforms (id TEXT PRIMARY KEY);
INSERT INTO platforms(id) VALUES
 ('youtube'),('instagram'),('tiktok'),('xiaohongshu'),('facebook'),('threads'),('blog'),('official'),('user');

CREATE TABLE categories (id TEXT PRIMARY KEY);
INSERT INTO categories(id) VALUES
 ('ramen'),('sushi'),('yakiniku'),('wagyu'),('tonkatsu'),('hamburg_steak'),('curry'),('udon'),('soba'),
 ('tempura'),('unagi'),('yakitori'),('izakaya'),('kaisendon'),('gyoza'),('matcha'),('dessert'),('cafe'),
 ('bakery'),('street_food'),('other');

CREATE TABLE creators (
  id TEXT PRIMARY KEY,
  name TEXT,
  platform TEXT NOT NULL REFERENCES platforms(id),
  url TEXT,
  audience TEXT CHECK (audience IN ('taiwan','hongkong','japan','international')),
  metadata_checked_at TEXT
);

CREATE TABLE posts (
  id TEXT PRIMARY KEY,
  platform TEXT NOT NULL REFERENCES platforms(id),
  url TEXT NOT NULL UNIQUE,
  title TEXT,
  creator_id TEXT NOT NULL REFERENCES creators(id),
  language TEXT,
  published_at TEXT,
  checked_at TEXT NOT NULL,
  metadata_checked_at TEXT,
  metadata_attempted_at TEXT,
  embeddable INTEGER NOT NULL DEFAULT 0,
  available INTEGER NOT NULL DEFAULT 1,
  adapter TEXT NOT NULL,
  content_hash TEXT NOT NULL
);

CREATE TABLE areas (
  id TEXT PRIMARY KEY, name_ja TEXT NOT NULL, name_en TEXT NOT NULL, name_zh TEXT NOT NULL,
  lat REAL NOT NULL, lng REAL NOT NULL, zoom REAL NOT NULL, priority INTEGER NOT NULL
);

CREATE TABLE stations (
  id TEXT PRIMARY KEY, name_ja TEXT NOT NULL, name_en TEXT, name_zh TEXT,
  lat REAL NOT NULL, lng REAL NOT NULL, osm_ids TEXT NOT NULL
);

CREATE TABLE restaurants (
  id TEXT PRIMARY KEY, name_ja TEXT, name_zh TEXT, name_en TEXT, single_branch INTEGER
);

CREATE TABLE branches (
  id TEXT PRIMARY KEY,
  restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
  status TEXT NOT NULL CHECK (status IN ('published','queued','rejected')),
  name_ja TEXT, name_zh TEXT, name_en TEXT, branch_ja TEXT,
  category TEXT NOT NULL REFERENCES categories(id),
  secondary_categories TEXT NOT NULL DEFAULT '[]',
  address TEXT, address_key TEXT, lat REAL, lng REAL,
  area_id TEXT REFERENCES areas(id),
  station_id TEXT REFERENCES stations(id), station_distance_m INTEGER,
  price_min INTEGER, price_max INTEGER, price_note TEXT, price_post_id TEXT REFERENCES posts(id) ON DELETE SET NULL,
  payment TEXT, solo_friendly INTEGER, ticket_machine INTEGER,
  website TEXT,
  gsi_title TEXT, gsi_level TEXT, gsi_lat REAL, gsi_lng REAL,
  osm_type TEXT, osm_id INTEGER, osm_name TEXT, osm_distance_m REAL, osm_similarity REAL,
  confidence REAL NOT NULL DEFAULT 0,
  verification_status TEXT CHECK (verification_status IN ('two_sources','human_reviewed')),
  verified_at TEXT,
  added_at TEXT NOT NULL,
  CHECK (status <> 'published' OR
    (name_ja IS NOT NULL AND address IS NOT NULL AND lat IS NOT NULL AND lng IS NOT NULL
     AND verification_status IS NOT NULL AND verified_at IS NOT NULL))
);

CREATE TABLE mentions (
  id TEXT PRIMARY KEY,
  post_id TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  branch_id TEXT REFERENCES branches(id) ON DELETE SET NULL,
  candidate_key TEXT NOT NULL,
  timestamp_seconds INTEGER,
  extracted_json TEXT NOT NULL,
  extractor TEXT NOT NULL,
  confidence REAL,
  UNIQUE (post_id, candidate_key)
);
CREATE INDEX mentions_branch ON mentions(branch_id);

CREATE TABLE dishes (
  id INTEGER PRIMARY KEY, name_ja TEXT, name_zh TEXT, name_en TEXT,
  dish_key TEXT NOT NULL UNIQUE
);
CREATE TABLE branch_dishes (
  branch_id TEXT NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  dish_id INTEGER NOT NULL REFERENCES dishes(id),
  position INTEGER NOT NULL,
  PRIMARY KEY (branch_id, dish_id)
);

CREATE TABLE opening_hours (
  branch_id TEXT PRIMARY KEY REFERENCES branches(id) ON DELETE CASCADE,
  osm TEXT, source TEXT CHECK (source IN ('osm','post','official')), checked_at TEXT, last_order TEXT
);
CREATE TABLE reservation_policies (
  branch_id TEXT PRIMARY KEY REFERENCES branches(id) ON DELETE CASCADE,
  walk_in INTEGER,
  reservation TEXT CHECK (reservation IN ('required','recommended','accepted','not_accepted')),
  reservation_url TEXT
);

CREATE TABLE provenance (
  id INTEGER PRIMARY KEY,
  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, field TEXT NOT NULL,
  value TEXT NOT NULL, source TEXT NOT NULL, retrieved_at TEXT NOT NULL,
  UNIQUE (entity_type, entity_id, field, source)
);

CREATE TABLE verifications (
  id INTEGER PRIMARY KEY,
  item_key TEXT NOT NULL,
  decision TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
  reviewer TEXT NOT NULL, decided_at TEXT NOT NULL,
  fields TEXT NOT NULL, source_fingerprint TEXT NOT NULL
);
CREATE INDEX verifications_item ON verifications(item_key, id);

CREATE TABLE user_submissions (
  id TEXT PRIMARY KEY, received_at TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL
);

CREATE TABLE review_queue (
  id INTEGER PRIMARY KEY,
  item_key TEXT NOT NULL UNIQUE,
  reason TEXT NOT NULL,
  payload TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open','decided','resolved')),
  decision TEXT, decided_at TEXT, created_at TEXT NOT NULL
);

CREATE TABLE jobs (
  id INTEGER PRIMARY KEY, command TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  status TEXT NOT NULL, summary TEXT
);

CREATE TABLE api_quota (
  provider TEXT NOT NULL, day TEXT NOT NULL, units INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (provider, day)
);
