-- Which branch each mention was given. Rows are kept after a mention disappears, so that an id is never
-- handed to a different place later.
CREATE TABLE branch_assignments (
  mention_id TEXT PRIMARY KEY,
  post_id TEXT NOT NULL,
  branch_id TEXT NOT NULL,
  restaurant_id TEXT NOT NULL
);
CREATE INDEX branch_assignments_branch ON branch_assignments(branch_id);

-- Ids that were merged into another branch. Decisions made under the old id still apply.
CREATE TABLE branch_aliases (alias TEXT PRIMARY KEY, branch_id TEXT NOT NULL);

-- First day an oEmbed check said a post is gone. A second day is needed before it is hidden.
ALTER TABLE posts ADD COLUMN unavailable_day TEXT;

INSERT INTO categories(id) VALUES ('gyukatsu');
