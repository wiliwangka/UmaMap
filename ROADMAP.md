# Roadmap

**Now:** Tokyo map, small verified dataset, local pipeline.

**Next**
1. Collect reels for the rest of Tokyo, Yokohama and the nearby cities (COLLECTION.md).
2. Add more reels, above all from Taiwan and Hong Kong creators and from Instagram and Facebook (links pasted by the owner), to grow toward 500 restaurants and 2,000 references. Reading each reel by hand will not reach that size, so agree a permitted way to find them first.
3. Install Ollama and measure extraction accuracy on a labelled sample before trusting it.
4. Turn on trending, hidden gems, walk-in, solo and low-Japanese modes once enough verified data exists.
5. Add a `404.html`, so that unknown addresses do not show the home page.

**Before listing all places in another area**
- Check places that only a brand name shows to be an internet café, such as マンボー (node/1669670230) and メディアカフェポパイ (node/5260255022).
- Check リラックス24 (node/5194071580, in the Ueno list) and D-Pocket: cafés with internet terminals and no cuisine, so possibly internet cafés.
- Count undated notes such as 閉店後、空き店舗 as closures, and keep karaoke pubs named カラオケ酒房 or カラオケ処. Neither occurs in the current data.
- Run `umamap area <id>` and read through the names for places that are not for eating.

**Later:** nearby video feed, creator pages, Osaka, Kyoto, Fukuoka, Sapporo, Nagoya, Kanazawa, PMTiles, PostGIS, offline guides, StationMelo integration, itineraries, group trips, phone reservations.

**Known small interface issues** (from review, not blocking)
- One failing import, for example when storage is full, holds back later edits until storage recovers.
- An automatic update reload can miss the last keystrokes of a note, or a delete made during a storage failure.
- A place added to an imported list during a storage failure at startup can lose that list.
- In Saved, marking a place visited under "Not visited" and closing its editor by keyboard drops focus to the page.
- A visitor who loads a new release while offline can see an empty map until the next normal load, because the cached old data has no reels. Nothing saved is lost.
- When the data cannot load at all, Saved shows the number of places but no rows.
- After a removal and Undo, reloading within a fraction of a second can still lose the saved place.
- In Safari's engine, leaving the page while the map pins load can log an `EncodingError`. Nothing visible breaks.

**Known small pipeline issues** (from review, not blocking)
- The same Facebook reel counts twice when it is given as `/reel/ID` and as `/share/r/CODE`. One profile written as `/people/<name>/<number>` and as `profile.php?id=<number>` counts as two creators. Fix both before the first Facebook reel is added.
- A Short from a creator's own file that gives only a channel name can appear under another channel with that name while YouTube is unreachable. Refuse name-only YouTube entries there too.
- In `manual_links.json`, a second link to the same TikTok video with a mistyped handle may hide the working one.
