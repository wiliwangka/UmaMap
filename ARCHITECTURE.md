# UmaMap architecture

Static-first. A Python pipeline on the owner's Mac turns permitted sources into a validated JSON dataset; the website is static files that read it. Visitors never trigger a backend or an AI call.

```
sources -> adapters -> extraction -> normalization -> branch resolution (GSI + OSM)
        -> dedupe -> confidence -> review queue | SQLite -> public JSON -> static site
```

## Stack
| Part | Choice | Reason | Monthly cost |
|---|---|---|---|
| Web | React, TypeScript, Vite, Tailwind CSS, Zustand | small static bundle | $0 |
| Map | MapLibre GL JS, OpenFreeMap vector tiles | no key; style URL is one constant so PMTiles can replace it | $0 |
| Favourites | IndexedDB (`idb`) | no accounts | $0 |
| Pipeline | Python 3.12 (uv), Pydantic, RapidFuzz, httpx, stdlib sqlite3 | runs on the Mac; no ORM or pandas needed at this size | $0 |
| AI extraction | rule-based by default; optional Ollama adapter; paid adapter interface, disabled | works with nothing installed | $0 |
| Hosting | Cloudflare Pages, uploaded from the Mac (see DEPLOY.md) | static | $0 expected |

No backend service. PostgreSQL/PostGIS and PMTiles are later options, see ROADMAP.md.

## Sources
Recommendations come only from reels: TikTok videos, Instagram Reels, YouTube Shorts and Facebook Reels. `reels.py` decides from the link whether a post is a reel, and the exporter refuses anything else. A person reads each reel and records its facts in `pipeline/seeds/reels.json`. The blog, RSS and YouTube Data API adapters stay in the code but a normal run does not use them.

`nameEn` and `nameZh` are display names, often our own translation. They never decide whether a restaurant matches a map entry; use `aliases` for that.

## Folders and ownership
| Path | Owner |
|---|---|
| `pipeline/` (code, tests, `seeds/`, `migrations/`), `data/`, `web/public/data/`, `.env.example` | backend |
| `web/` except `web/public/data/` | frontend |
| `pipeline/tests/`, `web/tests/` additions | tester |
| `*.md` at this level | lead |

`data/work/` (SQLite, caches, OSM extract) is private and git-ignored. Only `web/public/data/` is public.

## Rules that code must enforce
1. **Nothing invented.** Unknown is `null` and is displayed as unknown. Every non-null fact about a branch has a provenance row.
2. **Publishing gate.** A branch is published only when a real source mentions it AND its location is confirmed: the source's address geocodes to building-number level (GSI) AND a similarly named OSM food POI lies within 150 m; or a human approved it in the review queue. Everything else goes to the queue with a reason.
3. **Branches never merge on name alone.** Two mentions merge only if normalized names are similar AND the location agrees (same address, or within 80 m) or the branch name agrees. A mention naming a multi-branch chain without a branch goes to review.
4. **No third-party ratings.** Google and Tabelog ratings are never stored or shown. Views and likes from YouTube and Instagram are kept for at most 30 days in `reel_popularity`. They only order the reels of one place, each platform by its own views, and are never published, added up or put in backups. `popularityCheckedAt` in the data is the age of the oldest one used: after 30 days the site puts the newest reels first again, and hides YouTube titles and channel names.
5. **No copied content.** Store facts, links, creator names and permitted oEmbed metadata. No article prose, photos, thumbnails or video files.
6. YouTube metadata (title, channel name) has `metadata_checked_at`, is refreshed before 30 days, and is blanked if it cannot be refreshed.
7. Synthetic fixtures live only under test folders, have ids starting `fixture-`, and the exporter rejects such ids.
8. Adapters obey robots.txt, identify as `umamap/0.1`, rate-limit, back off, and stop using a host on 401/403/429. For one oEmbed video, 401/403 means only that video is unavailable. Failure of one adapter does not stop the run.
9. Opening hours are published only when every source that states them agrees; otherwise `null`, with each value kept in provenance.
10. User submissions count for nothing until a person approves them.

## Database (SQLite, numbered SQL migrations)
platforms, creators, posts, restaurants, branches, mentions (post x branch, timestamp, extracted JSON, confidence), dishes, branch_dishes, categories, areas, stations, opening_hours, reservation_policies, provenance (entity, field, value, source, retrieved_at), verifications, user_submissions, jobs, review_queue (reason, payload, status, decision, decided_at), branch_assignments and branch_aliases (keep branch ids stable), schema_migrations, api_quota.

## Area file
`web/public/data/areas/<area>.json` lists the OpenStreetMap food places near a station, separate from `umamap.json`. It leaves out closed places, bars without a cuisine, and places that are not for eating, such as internet cafés. These places have not passed the publishing gate, so the site must never show them as recommended or checked. `branchId` points to the recommended place when both are the same. A video is attached only when exactly one place fits its name and its address.

## Public dataset contract
`web/public/data/umamap.json`. The pipeline validates it with Pydantic and writes `umamap.schema.json` beside it. Keys are camelCase.

```ts
type Lang = "zh-Hant" | "en" | "ja";
type Category = "ramen"|"sushi"|"yakiniku"|"wagyu"|"tonkatsu"|"gyukatsu"|"hamburg_steak"|"curry"|"udon"|"soba"|"tempura"|"unagi"|"yakitori"|"izakaya"|"kaisendon"|"gyoza"|"chinese"|"italian"|"western"|"matcha"|"dessert"|"cafe"|"bakery"|"street_food"|"other";
type Platform = "youtube"|"instagram"|"tiktok"|"xiaohongshu"|"facebook"|"threads"|"blog"|"official"|"user";

interface Dataset {
  schemaVersion: 1;
  generatedAt: string;                 // ISO 8601
  attributions: { name: string; url: string; license: string }[];
  areas: { id: string; names: Record<Lang,string>; lat: number; lng: number; zoom: number }[];  // 10 priority areas + others used
  stations: { id: string; nameJa: string; nameEn: string|null; nameZh: string|null; lat: number; lng: number }[];
  creators: { id: string; name: string; platform: Platform; url: string|null; audience: "taiwan"|"hongkong"|"japan"|"international"|null }[];
  posts: { id: string; platform: Platform; url: string; title: string|null; creatorId: string; language: string|null; publishedAt: string|null; checkedAt: string; embeddable: boolean }[];
  branches: Branch[];
}
interface Branch {
  id: string;                          // stable slug, used in share links
  restaurantId: string;                // shared by branches of one restaurant
  nameJa: string; nameZh: string|null; nameEn: string|null;
  branchJa: string|null;
  category: Category; secondaryCategories: Category[];
  address: string; lat: number; lng: number;
  areaId: string|null;
  nearestStation: { stationId: string; distanceM: number } | null;   // straight line
  dishes: { nameJa: string|null; nameZh: string|null; nameEn: string|null }[];
  price: { minJpy: number; maxJpy: number|null; note: string|null; postId: string } | null;
  openingHours: { osm: string; source: "osm"|"post"|"official"; checkedAt: string } | null; // OSM opening_hours syntax
  lastOrder: string|null;
  walkIn: boolean|null; reservation: "required"|"recommended"|"accepted"|"not_accepted"|null;
  payment: ("cash_only"|"cash"|"card"|"ic"|"qr")[]|null;
  soloFriendly: boolean|null; ticketMachine: boolean|null;
  website: string|null; reservationUrl: string|null;
  mentions: { postId: string; timestampSeconds: number|null }[];     // at least 1
  verification: { status: "two_sources"|"human_reviewed"; checkedAt: string; osmUrl: string|null };
  addedAt: string;
  ranking: { score: number; reasons: { code: "creators"|"platforms"|"recent"|"verified"|"single_source"; value: number|null }[] };
}
```

## Ranking
`score` (0-1) = 0.6 x creator signal + 0.2 x recency of newest post + 0.2 x data freshness. Creator signal counts **distinct creators**, saturating at 4, so repeated posts by one creator add nothing. Unknown publish dates score 0 for recency. The browser combines this with distance when the user has a location. The interface says it measures how many creators recommended a place, not food quality. No platform metrics are used.

## Commands
```
cd pipeline && sh scripts/setup_env.sh          # once; keeps the venv off the exFAT drive
uv run umamap run                               # whole pipeline, incremental
uv run umamap area ueno                         # all OSM food places near a station, always last
uv run umamap review                            # local review page, 127.0.0.1 only
uv run pytest && uv run ruff check .
cd web && npm install && npm run dev | build | lint | typecheck | test | test:e2e
```

## First build tasks
- **T-1** pipeline core, seeds, resolution, export (backend)
- **T-2** map, list, detail, search, filters, favourites, three languages, light/dark, PWA (frontend)
- **T-3** review page, scheduling, YouTube/Ollama adapters (backend)
- **T-4** test pass at 390x844 and 1440x900, review, fixes (tester, reviewer)
