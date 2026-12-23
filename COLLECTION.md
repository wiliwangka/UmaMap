# Collecting reels, area by area

The owner asked on 2026-12-23 for restaurants and their reels across metropolitan Tokyo, then Yokohama, then the nearby cities, without stopping until it is done. This file is the checklist. Update it after every area.

## What "done" means
Every area below has been searched with the queries in "Method", and the last two searches for it found no new usable reel. It does not mean every restaurant: only places that a findable reel recommends are added.

## Method
1. Search the web for reels only: `<area> グルメ`, `<area> ラーメン`, `<area> ランチ`, `<area> 居酒屋`, `<area> カフェ`, with tiktok.com or youtube.com (Shorts) as the allowed site. Add English and Chinese searches for areas that visitors go to. Never contact Tabelog. Do not use the platforms' own search, sign in, or get round a block or a rate limit.
2. Open each reel's public page. Skip ads, paid partnerships, giveaways, reels without a named branch, and full-length videos.
3. Take the address from the reel. If it has none, confirm it on the restaurant's own page or in a second source.
4. Search for a closure or a move before adding the place.
5. Add an entry to `pipeline/seeds/reels.json`. No YouTube titles or channel names. Set `checkedAt` only after opening the link.
6. Run `umamap run`, then `umamap area ueno`, then the tests. Places that OpenStreetMap confirms are added. The others wait in the review queue, where only the owner decides.
7. Commit after each batch. Putting data online or pushing it needs the owner's approval.

Reels found but not yet added are in `data/work/candidates.jsonl` (not in git). TikTok pages are opened one at a time in the built-in browser, not fetched by a script. On 2026-12-23 47 pages were fetched in a row with a two-second pause; none was refused, but do not repeat it. The page's own data gives the creator, date, location tag and ad label.

## Stage 1: Tokyo
| Area | Status |
|---|---|
| Shibuya, Ebisu, Daikanyama, Nakameguro | in progress |
| Shinjuku, Shin-Okubo, Yoyogi, Kagurazaka, Takadanobaba | first pass only for Shinjuku |
| Harajuku, Omotesando, Aoyama | first pass |
| Ikebukuro, Otsuka, Sugamo | first pass only for Ikebukuro |
| Ueno, Okachimachi, Yanaka, Nippori | first pass only for Ueno |
| Asakusa, Kuramae, Oshiage | first pass only for Asakusa |
| Akihabara, Kanda, Jimbocho | first pass only for Akihabara |
| Ginza, Yurakucho, Shimbashi | first pass |
| Tokyo Station, Nihonbashi, Ningyocho | first pass only for Tokyo Station |
| Tsukiji, Toyosu, Tsukishima, Odaiba | in progress |
| Roppongi, Azabu, Hamamatsucho | in progress |
| Shinagawa, Gotanda, Meguro, Osaki | in progress |
| Kamata, Omori, Haneda | in progress |
| Shimokitazawa, Sangenjaya, Jiyugaoka, Futako-Tamagawa | in progress |
| Nakano, Koenji, Asagaya, Ogikubo | in progress |
| Kinshicho, Kameido, Monzen-Nakacho, Kiyosumi-Shirakawa | in progress |
| Kitasenju, Akabane, Itabashi, Nerima | in progress |
| Koiwa, Shin-Koiwa, Kasai, Katsushika | in progress |
| Kichijoji, Mitaka, Chofu, Fuchu | in progress |
| Tachikawa, Kokubunji, Hachioji, Machida | in progress |

## Stage 2: Yokohama and Kawasaki
The pipeline and the website cover this area since 2026-12-23.

| Area | Status |
|---|---|
| Yokohama Station, Minato Mirai, Sakuragicho, Noge | in progress |
| Chinatown, Motomachi, Kannai, Isezakicho | in progress |
| Shin-Yokohama, Kohoku, Tsurumi, Totsuka | in progress |
| Kawasaki Station, Musashi-Kosugi, Mizonokuchi, Noborito | in progress |

## Stage 3: nearby cities
| Area | Status |
|---|---|
| Kamakura, Enoshima, Fujisawa, Yokosuka | in progress |
| Omiya, Urawa, Kawaguchi, Kawagoe | in progress |
| Chiba, Funabashi, Matsudo, Kashiwa, Urayasu | in progress |
