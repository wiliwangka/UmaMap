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

Reels found but not yet added are in `data/work/candidates.jsonl` (not in git). TikTok pages are opened one at a time in the built-in browser. The page's own data gives the creator, date, location tag and ad label.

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
| Roppongi, Azabu, Hamamatsucho | not started |
| Shinagawa, Gotanda, Meguro, Osaki | not started |
| Kamata, Omori, Haneda | not started |
| Shimokitazawa, Sangenjaya, Jiyugaoka, Futako-Tamagawa | in progress |
| Nakano, Koenji, Asagaya, Ogikubo | not started |
| Kinshicho, Kameido, Monzen-Nakacho, Kiyosumi-Shirakawa | not started |
| Kitasenju, Akabane, Itabashi, Nerima | not started |
| Koiwa, Shin-Koiwa, Kasai, Katsushika | not started |
| Kichijoji, Mitaka, Chofu, Fuchu | not started |
| Tachikawa, Kokubunji, Hachioji, Machida | not started |

## Stage 2: Yokohama and Kawasaki
The pipeline accepts only Tokyo addresses and map data, so it must be extended first.

| Area | Status |
|---|---|
| Yokohama Station, Minato Mirai, Sakuragicho, Noge | not started |
| Chinatown, Motomachi, Kannai, Isezakicho | not started |
| Shin-Yokohama, Kohoku, Tsurumi, Totsuka | not started |
| Kawasaki Station, Musashi-Kosugi, Mizonokuchi, Noborito | not started |

## Stage 3: nearby cities
| Area | Status |
|---|---|
| Kamakura, Enoshima, Fujisawa, Yokosuka | not started |
| Omiya, Urawa, Kawaguchi, Kawagoe | not started |
| Chiba, Funabashi, Matsudo, Kashiwa, Urayasu | not started |
