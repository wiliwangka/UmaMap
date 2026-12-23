# Handover

For the next coding session. Read ARCHITECTURE.md first, then this file.

## State (2026-12-23)
- **Reels only.** Recommendations come from TikTok videos and YouTube Shorts, read one at a time and written to `pipeline/seeds/reels.json`. No Instagram or Facebook reels were found, because searching there needs a login. The old blog and video seeds are in `data/inputs/retired/`.
- **In the data:** 63 recommended places with 68 reels (57 TikTok, 11 YouTube Shorts), and 1,117 places around Ueno Station, 9 of them also recommended.
- **Review queue:** empty. The owner approved the last 34 places together in chat on 2026-12-23, without checking each one. Seven of their pins are accurate only to the block (海の幸 翔, ラーメン 雷, すし横, 駅弁屋 祭, 麺屋 周郷, できたて屋, おにやんま). That approval covers those 34 only: the owner decides every new place in the queue.
- **Collection in progress:** see COLLECTION.md for the areas left.
- **Interface:** Traditional Chinese, English and Japanese, switched in the header. Reels are links; nothing plays in the site.
- **Branch names read from free text are paused** after four failed reviews and wait for the owner's decision. A branch with a facility word in front (架空亭 ルミネ 仮町店) is read only partly but trusted as certain, and a branch followed by other text (架空亭 仮町店 2F) is missed. Reel entries state their branch in `branchSlug`, so they are not affected. Do not bring blogs back before this is fixed. `umamap area` uses `NameMatcher.own_branch` from this work, so keep it whatever is decided.
- **Live** at https://umamap.pages.dev since 2026-12-23, uploaded from this Mac. New data goes live only after another deployment; see DEPLOY.md. Nightly schedule not installed.

## Never run live yet
`refresh-osm`, blog and RSS fetching, the YouTube Data API, Ollama. All are tested with simulated responses only.

## Things that will catch you out
- The drive is exFAT. macOS creates `._*` files; delete them before `git add` and before deploying.
- `data/work/umamap.sqlite3` is not in git. It holds review decisions, so restore it from `data/backups/`; do not rebuild it.
- Run the data commands in the order given in README.md. `area` always comes last.
- One invalid entry in `reels.json` blocks the whole file. The export then refuses to shrink the map. Fix the entry; do not use `--force`.
- A place id is `restaurantSlug` plus `branchSlug`. An entry needs one of `branchSlug` or `singleBranch: true` to get its old id back. Changing an id makes visitors' saved copies show as "no longer in the data".
- YouTube titles and channel names never go into seed files. The pipeline fetches them, and they expire after 30 days (YouTube policy), so run it at least monthly.
- TikTok's oEmbed answers without a title even for invented videos, so it proves nothing. Open the link yourself, then set `checkedAt`. Never set the date without opening the link.
- Search the web for a closure before adding a place. Four of the first 67 had closed or changed.
- The site refuses links that are not reels. Its rules in `web/src/lib/url.ts` mirror `pipeline/src/umamap/reels.py`, and a unit test compares them.
- Agent definitions and workflow are in the repository's root `CLAUDE.md`. That file's docs/ folder belongs to a different app, Between Hours.

## Needs the owner
- Paste Instagram or Facebook reel links to add.
- A native reader for the English and Japanese texts.
- Approval before every deployment or push.
