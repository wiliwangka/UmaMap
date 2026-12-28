# UmaMap

去日本，不用再做美食功課。 / Discover Japan's best food without the homework.

A map of Tokyo restaurants that food creators show in short videos: TikTok, YouTube Shorts, Instagram Reels and Facebook Reels. It is already filled in when you open it, in Traditional Chinese, English and Japanese. Every place links to its reels, and its address is matched with a place on OpenStreetMap or approved by the owner. No account, no ads, no ratings copied from other sites.

**Status:** live at https://umamap.pages.dev. It has 3,897 restaurants (2026-12-28), about two thirds of them in Tokyo.

## Run the site
```bash
cd web && npm install && npm run dev
```
Open http://localhost:5178.

## Update the data
Needs [uv](https://docs.astral.sh/uv/). The first line is needed once.
```bash
cd pipeline && sh scripts/setup_env.sh
uv run umamap run
```
`uv run umamap review` opens a page on this computer for approving or rejecting places the pipeline could not confirm. Run `uv run umamap export` afterwards to update the site's data.

### Every food place around a station
```bash
uv run umamap area ueno
```
This lists the OpenStreetMap food places within 800 m of Ueno Station and attaches any reels listed in `data/inputs/area_videos.json` (none at the moment). The order matters: `refresh-osm` (only for newer map data), then `run`, then `review` and `export` if needed, and `area` last. If `area` refuses to write, it keeps the current file and says why.

### Add reels
Open the reel, read it, and add the link to `data/inputs/manual_links.json` with the restaurant's name and address, the creator, and `checkedAt` (when you opened it). Then run `uv run umamap run`. Links to blogs, photo posts and full-length videos are refused.

### Link YouTube Shorts in bulk
Needs `YOUTUBE_API_KEY` in `.env`.
```bash
uv run --env-file ../.env umamap scan-channels --searches 20 --names 60
uv run umamap look-up --lookups 3000
uv run umamap link-shorts
uv run --env-file ../.env umamap run
```
The first command reads whole channels and compares each description with our places and OpenStreetMap. The second looks up the addresses that are still open, one a second. Check a sample of the matches in `data/work/channel_matches.json` before the third command, which writes the certain matches to `pipeline/seeds/youtube_channels.json`. `--new` and `--labelled` add shops that are not listed yet. Details are in [COLLECTION.md](COLLECTION.md).

Optional keys go in `.env`, copied from `.env.example`. Nothing requires one.

## Documents
[Collecting reels](COLLECTION.md) · [Deployment](DEPLOY.md) · [Architecture](ARCHITECTURE.md) · [Data sources](DATA_SOURCES.md) · [Decisions](DECISIONS.md) · [Roadmap](ROADMAP.md) · [Handover](HANDOVER.md)

Contains data © OpenStreetMap contributors, available under the ODbL.
