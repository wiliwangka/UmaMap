# Collecting reels, area by area

The owner asked on 2026-12-23 for restaurants and their reels across metropolitan Tokyo, then Yokohama, then the nearby cities, without stopping until it is done. This file is the checklist. Update it after every area.

## What "done" means
Every area below has been searched with the queries in "Method", and the last two searches for it found no new usable reel. It does not mean every restaurant: only places that a findable reel recommends are added.

## Method
1. Search the web for reels only: `<area> グルメ`, `<area> ラーメン`, `<area> ランチ`, `<area> 居酒屋`, `<area> カフェ`, with tiktok.com or youtube.com (Shorts) as the allowed site. Add English and Chinese searches for areas that visitors go to. Never contact Tabelog. Do not use the platforms' own search, sign in, or get round a block or a rate limit.
2. Open each reel's public page. **Claude does not open TikTok or YouTube pages** (see below), so a reel waits until the owner has opened it or, for YouTube, the official API has answered. Skip ads, paid partnerships, giveaways, reels without a named branch, and full-length videos.
3. Take the address from the reel. If it has none, confirm it on the restaurant's own page or in a second source.
4. Search for a closure or a move before adding the place.
5. Add an entry to `pipeline/seeds/reels.json`. No YouTube titles or channel names. Set `checkedAt` only after opening the link.
6. Run `umamap run`, then `umamap area ueno`, then the tests. Places that OpenStreetMap confirms are added. The others wait in the review queue, where only the owner decides.
7. Commit after each batch. Putting data online or pushing it needs the owner's approval.

Reels found but not yet added are in `data/work/candidates.jsonl` (not in git). **TikTok: collecting by Claude is paused since 2026-12-23.** [TikTok's robots.txt](https://www.tiktok.com/robots.txt), first read that day, disallows the whole site for Claude's agents by name (`ClaudeBot`, `Claude-User`, `Claude-SearchBot`, `anthropic-ai`). The project brief says to respect robots rules. The TikTok reels already in the seeds were read before that, one page at a time in the built-in browser and 47 by a script. Do not open TikTok video, tag, topic or profile pages with Claude's tools, whatever the browser. The owner decides how to go on: the owner opens links, or YouTube Shorts are found through the official YouTube API.

**YouTube: opening Shorts pages by Claude is stopped since 2026-12-23.** [YouTube's terms](https://www.youtube.com/t/terms), first read that day, forbid access "using any automated means" without written permission. Its robots.txt allows `/shorts/`, but that exception is for public search engines. The 21 Shorts already listed were opened by Claude before that; the owner decided on 2026-12-23 to keep them. The permitted way to find more is the official YouTube Data API with the owner's free key. A description can be copied from a longer video, so link only shops that the Short itself names or shows. Until there is a key, new reels come only from links the owner has opened. With a key: `uv run --env-file ../.env umamap find-shorts "上野 グルメ"` for each area. It writes new, unpaid Shorts with their descriptions to `data/work/shorts.json` (not in git, 30 days at most). Pick shops from there and go on with step 3.

## Shorts in bulk: `scan-channels` and `link-shorts`
Added 2026-12-23, first run on real channels on 2026-12-24. The owner does not want to match thousands of restaurants by hand.

- `scan-channels` reads all uploads of a channel through the official API: 1 unit for 50 videos. Channels come from `data/inputs/youtube_channels.json`, from the Shorts in the seeds, and from `data/work/shorts.json`. `--searches 20` looks for more channels first, area by area. `--names 60` searches for the names of 60 listed shops, those that the most channels show first: whoever shows one of them probably shows others that we do not have. Together they are a walk through the graph of channels and shops (the owner's idea, 2026-12-23). Up to 90 searches a day. A run that meets the quota cap goes on from there the next time.
- A Short is linked only if its text gives the exact address of a listed place and its name, or if its title gives the name and the branch or phone number. A listed shop near the address does not count. If the text seems to list several shops or branches, the title must name the one. Paid, wide and longer videos are left out, and so are channels that carry the name of the shop or keep showing one restaurant (in a third of their Shorts, or ten times and in two thirds of the Shorts that name a shop we know).
- Results are in `data/work/channel_matches.json` (not in git, deleted after 23 days): `linked` (in the seeds already), `new` (on OpenStreetMap only), `labelled` (neither, but the description labels the name: `🏠：`, `店名：`, `【店舗情報】`), `unclear` (with the reason) and `waiting` (address not looked up yet: one scan looks up 600; `umamap look-up --lookups 3000` does more, one a second, without YouTube and without a key).
- **Check a sample of the matches against their descriptions before `link-shorts`.** Real descriptions are less tidy than the simulated ones.
- `link-shorts` writes only `linked` matches to `pipeline/seeds/youtube_channels.json`. `link-shorts --new` adds the new places too: do the closure search (step 4) for them first. `link-shorts --labelled` adds the labelled ones, which wait in the review queue. Do the closure search for those before the owner decides: many channels go back a year or more.
- A video can announce that its shop closes. On 2026-12-24 four listed shops had closed that way (コニシ, 果実園リーベル ハレザ池袋店, シンちゃんラーメン, 馳走麺 狸穴): look for 閉店, 営業を終了 and 移転 in the titles and descriptions after each import. ラ・ヴィア・ラ・カンパーニュ was found that way too. 龍の子 in Harajuku moves to 豪徳寺 after March 2027.
- The 331 places approved on 2026-12-24 were not searched for closures before they went in, and four of them had closed. The search goes through them now, the ones with the oldest videos first (129 done, two more were closed; nothing recent was found about Chinari Tokyo and 田村商店).
- On 2026-12-25 the whole map was compared with fifteen local lists of the shops that closed or moved in 2026 (ramen shops, Ikebukuro, Itabashi, Nakameguro, Futako-Tamagawa, Chiba, Kita ward, Shakujii, Ayase and Nakano): none of them is on the map. `data/work/tools/matchclosed.py` and `matchclosed2.py` do the comparison with the names in `closed2026.txt` and `closed2026b.txt`; short names also hit other shops, so look at each address.
- Shops that have closed, or may have, go into `pipeline/left_out.json` with the source. `link-shorts` skips them by name and address, because old videos keep showing them.
- A reel that complains about a shop is not a recommendation, so it stays out: on 2026-12-25 two were taken out, one about an insect in a sushi restaurant in Asakusa (its only reel) and one about customers who park illegally and insult the owner of a ramen shop in Kameido.
- Channels that belong to a restaurant or its landlord go into `pipeline/shop_channels.json` when their name does not show it, and so do channels that advertise. `link-shorts` then skips their Shorts. After each import, look at the channels with the most new Shorts: on 2026-12-25 the channels of 麺屋武蔵, of the noodle maker behind 麺彩房, of a restaurant company, a mail-order shop, a food importer and a kitchen supplier had come through, with 183 Shorts.
- Only the first posting of a video counts. Some channels post copies of the videos of other creators, or a creator's older videos again with a new date, so an old visit looks new. They go into `pipeline/shop_channels.json` too. On 2026-12-25 there were 16 of them, with 86 reels on the map; two more copies were taken out by hand. No restaurant lost its last reel. For five on the map only the copy had looked recent: a closure search found 銀座サンド, Gigio, 玉ひで and グリル グランド open, and 兆楽 道玄坂 is not confirmed yet. After each import, run `copies.py` (`data/work/tools`), which lists the linked Shorts whose text another channel posted before. A channel can also put its own old video online again, with a new date. `reposts.py` lists the places whose newest reel is one of those: 神の手 in Umezato had looked recent through such a video of August 2026, but it moved to Nakano in the spring of 2025.
- A Short stays off a pin if it shows something else than that restaurant: another shop that the restaurant only runs, a festival or fair away from the shop, a pop-up in the same building, or a text that was copied from another video. After each import, check the Shorts whose title names another known restaurant, whose text names the restaurant only as "run by", or whose restaurant has an everyday word as its name. On 2026-12-25 this check covered all 10,128 Shorts and took out 8 of them and three places (築地青空三代目別邸, PIER01, SCRAMBLE). A Short that is deleted by hand from `youtube_channels.json` does not come back. `words2.py` (`data/work/tools`) does this check for every name: it lists the Shorts in which the name of the restaurant is never marked as a name. In the afternoon of 2026-12-25 it led to three more wrong ones: "パープル" was the colour of a hydrangea in a video of another café in Niiza, "hello!" was the "Hello" of Hello Kitty in a shop in Shibuya PARCO, and a video of ハヌガ named ビョルジャン only as a neighbour in the same building. パープル and hello! left the map, because they had no other reel.
- A name that ends in 店 by itself (商店, 紅茶店) looks like a branch to the program, which then holds the shop back: "put the branch in branchJa" in the output of `link-shorts`. A person can settle it by adding the Short to `youtube_channels.json` with `branchJa`, or with `singleBranch: true`. On 2026-12-25 thirteen shops were settled this way, and eleven of them are on the map.
- If a closure search found a branch open, but `link-shorts` holds it back because another branch of that name is listed, look up the branch name (the operator's own site or the text of the Short) and add it with `byhand2.py` (`data/work/tools`). On 2026-12-25 thirty-two shops came in this way. `byhand2.py` also gives well-known chains their kind (日高屋: Chinese, てんや: tempura), where the title of a Short had led to "other" or a wrong one.
- A video of the last weeks is no proof that a shop stays open. On 2026-12-25 about 80 places that were already on the map were searched for closures: 茶珈堂 in Shibuya had closed on 2026-12-14, seven weeks after its last video, コメトステーキ in Edogawa is closing, and SHAMO NIBO MIX in Tama-Plaza closes on 2026-12-31. So repeat the closure search for the places on the map from time to time, the ones with the oldest last video first (`closing.py list N` in `data/work/tools`). Places that OpenStreetMap confirms came in with a Short of the last 180 days as the only sign that they are open: 584 of them never had a closure search. `unsearched.py N` lists them, oldest last reel first. In the afternoon of 2026-12-25 187 of them were searched, those with no reel after 14 September 2026 and some whose newest reel could be a repeat: 食堂 七彩 in Saginomiya has been closed since 31 July 2026 with no date for opening again, 神の手 has moved, and the others show no sign of closing.
- Some channels put old videos online again, and say so: 「掲載情報は、2023年7月当時」, 「2024年4月に撮影」, or a month at the end of the title. That month counts then, not the date of the Short (since 2026-12-25; before, 喫茶スカイ in Sugamo came in with a Short of October 2026, though it closed in February). The check for a moved shop still uses the date of the Short.
- A shop that is not listed yet needs a Short from the last 180 days, or an entry in `pipeline/still_open.json`: the closure search found nothing, with the day and a page about the shop. The others are counted as `shopsNotSeenLately` and wait for that search. (ろく月 in Asakusabashi closed in October 2026, four months after its newest Short.)
- No language model is needed: on 2026-12-24 the label rule read 114 of 115 names in the first test.
- Delete an entry from that seed file to undo it. That Short stays out, because `data/work/channel_state.json` remembers what was written. To keep a shop out, add it to `left_out.json` too, or its next Short brings it back.
- A page of tripnote.jp that says "サービスの提供を終了" on 2026-03-31 means tripnote itself, not the restaurant.
- On hold outside Tokyo since 2026-12-26: Next (name unclear), 天神橋 (a place name), Charming 中崎西 (a visitor wrote that it closed on 2026-09-23), 新世界 Oita (nothing found), いせのじょう 菊水 and 歴史を刻め 本店 (closed for a long time, no news of a reopening), き田たけうどん (other sources: 難波中2-4-17), とり藤 福島 (its site was closed on 2026-08-31), らーめん会 神戸 (one page says closed for now), 麺や偶もとなり 久茂地 (a blog says that the first shop closed), みやけうどん Fukuoka (a directory says closed, February 2026), キャッスル Okayama (closed for the time being since the autumn of 2025).
- `data/work/tools/newshops.py` lists the new places that both sources confirm and says which still need a closure search. `hold.py` runs after `--new` and takes out the places on hold, with the reason. `byhand3.py` adds branches that a rule holds back although the search found them open (26 on 2026-12-26).
- Before `--new`, repeat `look-up` until few Shorts are `waiting`: a newer one can show that a shop has moved. Another address for the same name keeps a shop out, unless each address was still seen 60 days after the other one first turned up and they are 500 m apart: then these are two shops. At the new address, two channels or a closure search must say so, so a search can let a chain's branch in. A second address for the same branch, or for a shop with `singleBranch`, stays out. Run `umamap run` afterwards, and `umamap area ueno` last.
- Compare the published places before and after `umamap run`: none may disappear. The first run after a large import takes over an hour, because YouTube is asked once a second whether each new Short still exists.
- A new shop gets its food category from OpenStreetMap's `cuisine`, its own name, OpenStreetMap's `amenity`, or two video titles or more that agree. Otherwise it stays "other": do not guess.
- Checked on 2026-12-23 in a copy of the project, with one simulated Short for each of the 961 listed places: 936 linked, none to a wrong shop, and all 812 published places stayed.

## Progress
2026-12-28: 4,569 places in the local data (Tokyo 2,684, Kanagawa 320, Chiba 136, Saitama 139), 150 waiting for the owner. Of these, 325 come from the list that the owner approved on 2026-12-24 and 198 from the list of 2026-12-25. The live site has had the same 3,897 places and 15,120 reels since the afternoon of 2026-12-28.

The walk through the YouTube channels so far (2026-12-25): 1,126 channels known, 1,101 read to the end, 5 very large ones partly; 20 are known by their name only and give no id. No known channel is unopened. New ones turn up when the names of listed shops are searched (`--names`, 90 a day): 90 searches found 256 channels on 2026-12-25. All addresses found so far have been looked up. About 5,800 more addresses are named only in descriptions (`labelled`); nothing of them is imported. For 224 shops among them, two channels or more give the same name and address and one visit is recent (86: three channels or more; an earlier count of 405 took different shops in one building for one). A random ten were searched on the web on 2026-12-24: all ten exist at that address, none is reported closed. On 2026-12-25 all of them were searched: 170 are open (recorded in `still_open.json`), none has closed, and for the rest there is no news of 2026, or the row is a double or not a restaurant. The list for the owner is `data/work/restaurants_to_approve.md` (not in git). The owner approved it on 2026-12-25 (199 restaurants, 198 added). The owner decides whether that is proof enough for the map. `data/work/tools/labprop.py` and `offer.py` make the list.

Older shops: about 1,300 more were on OpenStreetMap but have no Short of the last 180 days, so each needs the closure search first. 398 were searched on 2026-12-24: 291 are in `still_open.json`, and twenty-four are in `left_out.json` (たいこ茶屋 is closed at present; あだち in Akihabara, むかん 初台, 翔竜 in Kita-Senju and しばらく in Nihonbashi have closed; one site says so of 餃子荘ムロ; 三田製麺所 has left 恵比寿南2-1-12, and 支那そば屋 雅 in Kami-Hoshikawa and らーめんラブル in Sangenjaya have closed; so have 横濱家 駒岡店 and つけ麺まるや 横浜三ツ境駅前店; 京鼎樓 恵比寿本店 is closed at present; Yahoo Maps shows 影武者 in Akihabara as closed; ペガサス in Hakusan and 俺の空 in Takadanobaba have closed; so have 麺屋こうじ in Kashiwa, のりあき 美々 in Asakusa, 道とん堀 in Okachimachi, 麺房 八角 in Okurayama, ふくのや 与野店, シェ・アンドレ in Ningyocho and 太陽のトマト麺 in Toyosu; 丸太ごうし in Asakusa has moved; 翁そば in Asakusa is closed for a renovation). Eighty-three are in neither list. On 2026-12-25 another 1700 were searched: 1094 are in `still_open.json`, 135 in `left_out.json` (麺屋 さくら井 has moved within Mitaka; 一風堂 at 岡野1-12-10 and らーめん大 in Koenji closed some years ago; 俺のステーキ in Kichijoji closes on 2026-12-31; もうやんカレー 西新宿リビング店 closed in September 2026; Rue Favart in Ebisu closed in January 2026; とんかつ七井戸 has moved from 神宮前3-42-11), 471 in neither (look again for news of 千世 in Haneda; 磯丸水産 吉祥寺本町1-2-8 seems to have become 磯丸水産食堂 in 2021; Retty says that SITA in Nakameguro may have closed, though it has reviews of September 2026). シモキタ洋麺店: a blog comment of January 2026 expects this location to close within the year. いちかつ (Ryogoku): a local guide lists it among former shops. サカエヤ (東上野1-6-3): the search found nothing about it. シチュー屋 (Kita-Senju): closed in April 2025 and opened again in a smaller room in October 2025, with no news since. はなび (東神田): no news of 2026. かつや (浅草2-12-6): the chain gives 2-9-14 for its Asakusa shop. #カツ丼は人を幸せにする (日本橋蛎殻町): its site gives opening hours, but one listing says that it has closed. 三百屋 (神泉町12-4): several floors, and the listings disagree. Locale (目黒1-17-22): the search found nothing about it. 魚真 (墨田4-1-12): most listings give 4-1-2. 宍道湖しじみ中華蕎麦 琥珀 (西六郷): only news of its other shops. 利しり (歌舞伎町2-27-7): no news of 2026, and another address on the district's own site. No news of 2026: かみの屋 (西綾瀬), 日本油党 (宇田川町24-10), ハングリーヘブン (目黒), とりかつ チキン (道玄坂), ピッツェリア カンテラ (神宮前6-28-6), 二代目 魚々子 (西新宿7-19-22), ダ オカピート (天沼), どさん子 (千住1-23-11), ピリリ (外神田3-7-8), ロス・アンジェルス (勝田台南), 増田屋 (三鷹市中原), Film Coffee and Things (三軒茶屋), 喫茶ニト (千駄木), わた井 (足立区谷中), せんだい (星川3-7-27), スプレッド (目黒本町), 栄華 (所沢), HEMP CAFE TOKYO (東3-17-14), 児ノ木 (上落合), TEA TATAMO! (駒沢). 日高屋 (綱島西2-6-28): the chain gives 綱島西1-11-2. Nor of these: かつぎや (東柏ケ谷), 銀座 圓 (銀座6-12-15), 飛葉 (東十条), 来集軒 (西浅草), 長崎チャンポン百万石 (田島), サラダニース (西新宿4-17-3), ovgo (小伝馬町), Espresso Factory (千駄木), 平太周 味庵 (大崎), わいず (外神田3-7-8), 大松 (鍛冶町2-12-13), デリス (経堂), 青山餃子房 (青戸), 宝寿し (船橋1-8-12), 英鮨 (上野4-2-11), 磯丸水産 (外神田1-16-10), 甲州屋 (浦和), 冨㐂庵 (上荻), カリー カイラス (道玄坂), ブルズ亭 (中野区本町), 伊太八 (白銀町), 味楽 (上野), 栃木屋 (南千住), 天ぷら松島 (船橋), 五十番 (八王子), 鳥焼しん助 (高円寺南), どん八食堂 (東糀谷), 野むら (浅草橋), 焦乃香 (志木), つじ田 (豊洲4-7-2), 日の出屋 (柳原), 麺庵大和 (市谷台町), YELLOW CAFE (代沢), TOS CURRY (足立区梅田), カヤバ珈琲 (谷中), Babusya REY (吉祥寺), ONIBUS COFFEE (上目黒2-14-1), 町田家 (原町田), PiaPia (八王子), とれまろ (高円寺北), REiS KEBAB (歌舞伎町2-45-2). 日本橋店 and 銀座本店 are not names of shops. Other addresses in the listings: 喜くばり (上野4-2-1), Micasadeco & cafe (神宮前6-16-5), からし亭 (高円寺南1-6-3). 俺流塩らーめん (宇田川町31-9): no listing gives this address. あづま家 (西日暮里3-2-2): one magazine marks it as closed, a local guide of April 2026 does not. 猿田彦珈琲 (恵比寿1-6-6): closed for a renovation in November 2026. 蒙古タンメン中本 (錦糸3-14-5): a delivery site shows it as paused, and nothing says why. にのや (西新宿1-4-2): this is the address of its second shop, にのや はなれ. よね田 (西荻北3-19-1): the listings give 西荻南3-11-10. (These numbers include the shops of the list for the owner, see above, and places that are on the map already.) By 2026-12-25 every shop on this list had had its search, chains included. The ones in neither list can be searched again after some months.

What works best:
- Round-up reels name five or more places with addresses. Good accounts: `tokyooishii` and `kinnikuchiwawa` (Tokyo), `mitsuyocchi` (Noge, Yokohama), `komasi`, `saitamannsai` and `saitamagourmet1` (Saitama), `chiba.2021`, `chiba.drive` and `yuma__gourmet` (Chiba), `machida1gourmet` (Machida), `wolf.0313` and `joker_gourmet`.
- Before the closure search, compare the name and address with the OpenStreetMap data. Do the places that it confirms first: they go on the map without waiting. The rest only fills the review queue.
- Searches by dish ("東京 うどん 名店") find well-known shops, and OpenStreetMap has most of those. Searches by area find newer shops, which mostly end in the review queue.
- When the reel gives no address and the shop has more than one branch, the reel must say which branch it shows. If it doesn't, leave the place out (example: 切麦や 甚六). The pipeline does not check this.
- OpenStreetMap still lists closed shops (example: 幸楽, closed in May 2025), so do the closure search for every place.
- Another shop with the same name can stand within 150 m, which is as near as the pipeline asks for (example: two 鶴亀 in Kanda). When the OpenStreetMap entry is more than 60 m from the official position of the address, check that it is the same shop.
- Addresses in captions can have slips (example: もつ焼でん 中目黒店, 1-30-4 for 1-30-14). When the closure search shows another address, use the shop's own page.
- Good accounts for yakiton and coffee houses: `kitchen_taro` (some #pr) and `kissa_memory`.
- Searches that name several famous shops of one district find reels about those shops (example: "浅草 グリル佐久良 まさる"). `kannainanka` covers Kannai and Isezakicho with full addresses.
- The official address service knows most of Naka-ku, Yokohama, only to the block, so places there always wait for the owner.
- Two more closures that OpenStreetMap still lists: 天浜 (May 2026) and 麺庵 利休 (December 2026).
- Searching for several long-established shops by name in one query finds more places that OpenStreetMap also has, so more of them can be confirmed without waiting for the owner.
- Other good accounts: `gourmet_lab_jp`, `wagyu_journal`, `yuuuuto38`, `umaimise`, `highcosper_gourmet` (some #PR).
- Kamakura, Asakusa and other places with many visitors are well covered in OpenStreetMap: 7 of 10 shops from one Kamakura round-up were confirmed at once. Look for more round-ups with addresses there.
- 豊島屋菓寮 八十小路 (Kamakura) is closed for repairs until late December 2026: check it again in January 2027.
- Two shops at one address both go to review, also when one of them is on the map already: check the "lost" line after each run.
- OpenStreetMap sometimes has only the English name (ENOSHIMA PUDDING, PICO). Add it as an alias when a listing uses it for the same address.
- Tripnote pages carry a notice "2026年3月31日をもちましてサービスの提供を終了". It is about the travel site, not the shop. Pathee and Miil have similar ones.
- English reels by visitors (example: `imma_eat_this`, `biteswithlily`) name shops that OpenStreetMap has: 5 of 7 new places were confirmed at once.
- The helper scripts are kept outside git in `data/work/tools`.
- More good accounts: `salty_gourmets` (often with the exact location tag) and `bassy_gurume` (full addresses, some #PR).
- A reel can be paid without #PR in its text: TikTok shows a "Paid partnership" label on the page (example: dacō 御茶ノ水). Check for both.
- A shop can move after the reel (example: いちり, November 2025). Use the new address and say so in `reviewNote`.
- One session turn has 200 web searches, refilled at about 100 an hour. When they run out, commit and report. The hourly restart goes on from there.
- `saitamagourmet1` and `kanagawa_food` mix in paid reels. Check for #PR each time.

## Stage 1: Tokyo
| Area | Status |
|---|---|
| Shibuya, Ebisu, Daikanyama, Nakameguro | in progress |
| Shinjuku, Shin-Okubo, Yoyogi, Kagurazaka, Takadanobaba | in progress |
| Harajuku, Omotesando, Aoyama | in progress |
| Ikebukuro, Otsuka, Sugamo | in progress |
| Ueno, Okachimachi, Yanaka, Nippori | done 2026-12-23: the last two searches found no new usable reel |
| Asakusa, Kuramae, Oshiage | in progress |
| Akihabara, Kanda, Jimbocho | in progress |
| Ginza, Yurakucho, Shimbashi | in progress |
| Tokyo Station, Nihonbashi, Ningyocho | in progress |
| Tsukiji, Toyosu, Tsukishima, Odaiba | done 2026-12-23: the last two searches found no new usable reel |
| Roppongi, Azabu, Hamamatsucho | done 2026-12-23: the last two searches found no new usable reel |
| Shinagawa, Gotanda, Meguro, Osaki | in progress |
| Kamata, Omori, Haneda | done 2026-12-23: the last two searches found no new usable reel |
| Shimokitazawa, Sangenjaya, Jiyugaoka, Futako-Tamagawa | in progress |
| Nakano, Koenji, Asagaya, Ogikubo | in progress |
| Kinshicho, Kameido, Monzen-Nakacho, Kiyosumi-Shirakawa | in progress |
| Kitasenju, Akabane, Itabashi, Nerima | done 2026-12-23: the last two searches found no new usable reel |
| Koiwa, Shin-Koiwa, Kasai, Katsushika | in progress |
| Kichijoji, Mitaka, Chofu, Fuchu | done 2026-12-23: the last two searches found no new usable reel |
| Tachikawa, Kokubunji, Hachioji, Machida | done 2026-12-23: the last two searches found no new usable reel |

## Stage 2: Yokohama and Kawasaki
The pipeline and the website cover this area since 2026-12-23.

| Area | Status |
|---|---|
| Yokohama Station, Minato Mirai, Sakuragicho, Noge | in progress |
| Chinatown, Motomachi, Kannai, Isezakicho | done 2026-12-23: the last two searches found no new usable reel |
| Shin-Yokohama, Kohoku, Tsurumi, Totsuka | done 2026-12-23: the last two searches found no new usable reel |
| Kawasaki Station, Musashi-Kosugi, Mizonokuchi, Noborito | done 2026-12-23: the last two searches found no new usable reel |

## Stage 3: nearby cities
| Area | Status |
|---|---|
| Kamakura, Enoshima, Fujisawa, Yokosuka | done 2026-12-23: the last two searches found no new usable reel |
| Omiya, Urawa, Kawaguchi, Kawagoe | in progress |
| Chiba, Funabashi, Matsudo, Kashiwa, Urayasu | in progress |

## Stage 4: the rest of Japan
Since 2026-12-26 the owner wants the whole country. No area is searched by name yet. The channels that were read for Tokyo also show other places, and those go first.

| Area | Status |
|---|---|
| Reels already found that give an address elsewhere | done 2026-12-26: about 2,500 reels and 487 addresses, but most are travel or street videos. OpenStreetMap confirms 11 restaurants. Seven were found open, and six of them are on the map (Sapporo, Sendai, Tendo, Suita, Nagasaki, Naha) |
| Osaka, Kobe, Kyoto, Nara | in progress: the one search "大阪 グルメ" on 2026-12-26 led to channels with 239 confirmed places outside Greater Tokyo that have a Short of the last 180 days, 140 of them in Osaka. All but five were searched for closures that day (the results are in `data/work/far_checked.json`): two had closed, about a dozen are unclear, and 190 are on the map. Not searched: ねぎし, バケット, 天ぷら寿し米福 and スナックパーク (several shops at one address) and スシロー. 104 older places wait for a closure search. Kyoto and Nara have no channel yet |
| Nagoya, Shizuoka | in progress: city searches on 2026-12-27 and 28; the 252 recent places found before are checked and imported on 2026-12-28 (24 in Aichi, 10 in Shizuoka on the map) |
| Fukuoka, Kumamoto, Nagasaki, Kagoshima | in progress, the same (40 in Fukuoka, 6 in Kumamoto) |
| Sapporo and Hokkaido | in progress, the same (18) |
| Okinawa | in progress, the same (10) |
| Hiroshima, Okayama, Takamatsu, Matsuyama | in progress, the same (30 in Hiroshima, 7 in Okayama) |
| Sendai and the north | in progress, the same (40 in Miyagi) |
| Kanazawa, Niigata, Nagano, Gunma, Tochigi, Ibaraki, Yamanashi | in progress, the same (9 in Niigata, 5 in Ishikawa) |

The channels read so far are about Tokyo, so the other cities need their own channels: search 100 names a day (`foreign.py` as a model, with "大阪 グルメ" and so on). On 2026-12-26 only "大阪 グルメ" was searched, because the 100 searches were used up.

## Reels in English and Chinese
- `data/work/tools/foreign.py` makes one day of searches in English and in Traditional and Simplified Chinese (89 on 2026-12-26, 85 new channels). `find-shorts --language en` does one.
- These channels often give no address, or only an English name. A reel counts only when the place is certain, as always.
- On 2026-12-26 the map had 259 reels in English (114 places), 201 in Chinese (160 places) and 35 in Korean (23 places).
- `data/work/tools/spoken.py` asks YouTube for the language setting, and `setlang.py` writes the language of every reel again.

## Instagram (since 2026-12-27)
- `data/work/tools/igread.py <count>` reads creators through Meta's official Business Discovery and stops at 75% of Meta's limit, so run it again later. The usernames come from the YouTube creators' own descriptions (203). It needs `INSTAGRAM_ACCESS_TOKEN` in `.env`; error 190 means that the key has expired.
- `igmatch.py <address lookups>` leaves out ads and matches with the same checks as for YouTube. With `--write` the reels of listed restaurants go to `pipeline/seeds/instagram_creators.json`. New restaurants need a closure search first.
- 2026-12-27: 308 reels written by the end of the day. All 203 usernames were tried: 108 read in full, 46 only one page because it had few addresses, 49 not readable (private or not a professional account). The key in `.env` was made on 2026-12-27 and lasts about 60 days. `data/work/ig_todo.json` lists the new restaurants with a reel since July; those without a closure search come next.
- `igextend.py` exchanges the key for one of about 60 days. It needs `META_APP_SECRET` in `.env`.
- Usernames that the owner gives go into `data/work/ig_extra.json`; igread.py takes them first and reads all their reels (up to 1,500). 2026-12-28: `tokyo._gourmet` (1,441 posts) gave 97 reels of listed restaurants from its newest 686; the rest is still to read.
- 2026-12-28: the owner sent screenshots of creators' Facebook pages; their Instagram usernames were found by web search and are in `ig_extra.json`. `salty_gourmets` alone gave 298 reels of listed restaurants. eatmo (日本餐廳代訂服務) sells bookings, so it is left out. No username found for WanderMate TOKYO.

## Kumamoto
There was a strong earthquake in late July 2026. A restaurant in Kumamoto prefecture needs a sign that it opened again: a reel, review or notice from after that.

## City searches
On 2026-12-28, 90 searches found 262 new channels; 1,763 of 1,770 channels are read to the end. The new places from there need `newshops.py`, closure searches, and then `link-shorts --new`, `hold.py`, `fixnew.py`.
- New restaurants from Instagram: the ones whose closure search was fine are under `ig` in `far_checked.json`, and `igmatch.py --write` adds their reels. 29 on 2026-12-28.
