# Handover

For the next coding session. Read ARCHITECTURE.md first, then this file.

## State (2026-12-25)
- **Reels only.** Recommendations come from TikTok videos, YouTube Shorts and Instagram Reels: `pipeline/seeds/reels.json` was read one at a time, `pipeline/seeds/youtube_channels.json` comes from the official YouTube API (`link-shorts`). `pipeline/seeds/instagram_creators.json` comes from the official Instagram API (`data/work/tools/igread.py`, then `igmatch.py --write`). There are no Facebook reels yet. The old blog and video seeds are in `data/inputs/retired/`.
- **In the local data:** 5,240 recommended places with 17,269 reels (608 TikTok, 15,677 YouTube Shorts, 984 Instagram) by 1,496 creators, and the places around Ueno Station. The live site has the same, see below.
- **Area covered:** all of Japan since 2026-12-26, in code and map data. Nearly all places are still in Tokyo, Kanagawa, Saitama and Chiba, because the collection went through those first. The website and the review page accept positions anywhere in `ROWS` in `pipeline/src/umamap/osm.py`. `refresh-osm` asks 112 questions with ten seconds between them, so it takes about 20 minutes. When it stops, the next run goes on where it was. The six Tokyo areas whose station name also exists elsewhere (神田, 中野, 赤坂, 府中, 浦安, 大森) are found by the station nearest to Tokyo.
- **Review queue:** 151 collected places wait for the owner. On 2026-12-24 the owner approved a list of 331 restaurants in chat, not confirmed by OpenStreetMap: at least two channels give the same name and address, with a Short of the last 180 days. 325 were added. SOBOONG has moved, so its old address is in `left_out.json`. Five lie outside the area that the website accepts and still wait: 茂八寿司, ハッピードーナッツ 茂原店, 娘娘 上尾店, 濱岡屋 and アルバトロス. Earlier, the owner approved the last 34 places together in chat on 2026-12-23, without checking each one. Seven of their pins are accurate only to the block (海の幸 翔, ラーメン 雷, すし横, 駅弁屋 祭, 麺屋 周郷, できたて屋, おにやんま). The same day the owner approved 304 more from the waiting list: address exact to the building, no note, not confirmed by OpenStreetMap. 302 were added. くろば亭 (outside the covered area) and 鶴見川橋もつ肉店 (the reel does not say which branch) had a problem that the list did not show, so they still wait. Later that day the owner approved 247 more: no note, pin exact (21) or accurate only to the block (226), and no open point except the missing OpenStreetMap match or building number. Eight more without a visible note had a hidden problem and still wait. These approvals cover those places only: the owner decides every new place in the queue. On 2026-12-25 the owner approved a list of 199 in chat: two channels or more give the same name and address, and OpenStreetMap does not confirm it. For 170 a web search had found them open, and the owner answered "open" for the other 29 on a private claude.ai page, "Restaurant check" (slug `c82224fb-2797-4cfe-8b63-0cabec55e0fd`, collection `checks`, ids from `data/work/tools/mkchecker.py`). Ten of those answers came within a fifth of a second of the one before, so they may be double taps. 198 were added; 丹沢大山五右衛門 in Hadano lies outside the area that the website accepts and waits. The page is for looking places up by hand on Google Maps and Tabelog. The program itself reads neither site, because their terms do not allow it.
- **Collection in progress:** see COLLECTION.md for the areas left.
- **Interface:** Traditional Chinese, English and Japanese, switched in the header. Reels are links; nothing plays in the site.
- **Branch names read from free text are paused** after four failed reviews and wait for the owner's decision. A branch with a facility word in front (架空亭 ルミネ 仮町店) is read only partly but trusted as certain, and a branch followed by other text (架空亭 仮町店 2F) is missed. Reel entries state their branch in `branchSlug`, so they are not affected. Do not bring blogs back before this is fixed. `umamap area` uses `NameMatcher.own_branch` from this work, so keep it whatever is decided.
- **Live** at https://umamap.pages.dev since 2026-12-23, uploaded from this Mac. Last upload: 2026-12-30, deployment `fd2350df`, with 5,240 places and 17,269 reels, 984 of them from Instagram. The one before (2026-12-28, 3,897 places) is `3b3ef948`, before that `e0fcd4ce`, `19220352` (2026-12-27, 3,148 places), then `276dabe6` (2026-12-26, 3,097 places), and before that `33169edb` (2,859 places), and before that `21b4b3e2` (1,968 places). Places collected after that are only local. New data goes live only after another deployment; see DEPLOY.md. Nightly schedule not installed.

- **Shorts in bulk:** `scan-channels` and `link-shorts` read whole YouTube channels with the owner's key since 2026-12-24, see COLLECTION.md.

## Never run live yet
Blog and RSS fetching, Ollama. Both are tested with simulated responses only.

## Things that will catch you out
- The drive is exFAT. macOS creates `._*` files; delete them before `git add` and before deploying.
- `data/work/umamap.sqlite3` is not in git. It holds review decisions, so restore it from `data/backups/`; do not rebuild it.
- Run the data commands in the order given in README.md. `area` always comes last.
- One invalid entry in `reels.json` blocks the whole file. The export then refuses to shrink the map. Fix the entry; do not use `--force`.
- A place id is `restaurantSlug` plus `branchSlug`. An entry needs one of `branchSlug` or `singleBranch: true` to get its old id back. Changing an id makes visitors' saved copies show as "no longer in the data".
- Claude must not open YouTube Shorts pages by script: YouTube's terms forbid automated access. Use the Data API with the owner's key: `umamap find-shorts` (never run with a real key yet).
- YouTube titles and channel names never go into seed files. The pipeline fetches them, and they expire after 30 days (YouTube policy), so run it at least monthly. `data/work/shorts.json` holds YouTube data too: while it exists, run the pipeline weekly, or delete the file once the shops are picked.
- TikTok's oEmbed answers without a title even for invented videos, so it proves nothing. A person opens the link, then sets `checkedAt`. Never set the date without opening the link. Claude must not open TikTok pages: TikTok's robots.txt disallows Claude's agents (see COLLECTION.md).
- Search the web for a closure before adding a place. Four of the first 67 had closed or changed. OpenStreetMap still lists closed places too (天狗北越ラーメン closed in January 2026), so a map match does not replace this search.
- The site refuses links that are not reels. Its rules in `web/src/lib/url.ts` mirror `pipeline/src/umamap/reels.py`, and a unit test compares them.
- Agent definitions and workflow are in the repository's root `CLAUDE.md`. That file's docs/ folder belongs to a different app, Between Hours.

## Needs the owner
- Paste Instagram or Facebook reel links to add.
- A native reader for the English and Japanese texts.
- Approval before every deployment or push.
