# Data sources

Checked 2026-12-22 and 2026-12-23. "Search summary" means the finding came from a search result about the official page, and the full legal text was not read. Read the linked page before relying on it.

## Reels (the only source of recommendations)
| Platform | How reels are found | How each one is checked |
|---|---|---|
| TikTok | web search results. **Paused for Claude since 2026-12-23:** [robots.txt](https://www.tiktok.com/robots.txt) (read directly that day, for the first time) disallows the whole site for Claude's agents by name | until then the public page was opened by Claude: caption, creator, location tag, ad and paid-partnership labels. From now on the owner opens the page |
| YouTube Shorts | web search results. **Stopped for Claude since 2026-12-23:** the [terms](https://www.youtube.com/t/terms) (read directly that day, for the first time) forbid access "using any automated means" without written permission | until then the public page was opened by Claude for the description and paid label. From now on: the official Data API with the owner's key, or the owner opens the page. oEmbed answers with a portrait size for a Short and landscape for a normal video |
| Facebook Reels (and Instagram by web search) | **not found.** About ten searches returned only profile and restaurant pages. Searching inside the platforms needs a login, and their APIs need Meta's approval | links pasted by the owner can be added once opened and read |

Four places are named in a reel that gives no address. Their addresses were confirmed elsewhere: うなぎ色川 on [its own page](https://gexc200.gorp.jp/), and 牛かつ壱弐参, 浅草メンチ and みなとや from an earlier published address that OpenStreetMap agrees with. 牛かつもと村 新宿本店 was also checked on [its own page](https://www.gyukatsu-motomura.com/store/Shinjuku-Main_Store).

**Posting dates on TikTok** are worked out from the video number, whose first 32 bits are the upload time. TikTok does not document this. On 2026-12-23 three videos were compared with the timestamp in their own page, and all three matched.

## Other sources we looked at
| Source | Class | How | Limits and rules |
|---|---|---|---|
| YouTube Data API v3 | Official API: `umamap find-shorts` searches for Shorts, `umamap scan-channels` reads whole channels | needs the owner's free API key; in use since 2026-12-24 | two free quotas a day, reset at midnight Pacific time: 100 searches (`search.list`), and 10,000 units for everything else ([overview](https://developers.google.com/youtube/data/getting-started), read as a search summary on 2026-12-23). Our caps are 90 searches (`YOUTUBE_DAILY_SEARCH_CAP`) and 5,000 units (`YOUTUBE_DAILY_QUOTA_CAP`). Paid Shorts are left out by YouTube's own label (`paidProductPlacementDetails`) and by `#PR` |
| YouTube oEmbed | Official endpoint, no key | checks a known link, returns title and channel | Tested, works. No description or publish date |
| TikTok oEmbed | Official endpoint, no key | same | Worked early on 2026-12-22. Later that day it answered without a title or creator, even for an invented video, so links must be opened by hand |
| Instagram, Facebook, Threads oEmbed | Official endpoint | embeds a known public post | Meta announced tokenless access in June 2026, but its reference page still says a token is needed. Untested. [Announcement](https://developers.facebook.com/blog/post/2026/06/15/tokenless-access-to-meta-oembed-apis/) (search summary) |
| Blogs | **Not used** since the switch to reels | the code is kept but not run | |
| Creator feeds, creator JSON | Creator authorization | creator supplies the data | none signed up yet |
| Instagram Business Discovery | Official Meta API, the owner's app and key | reels, dates and captions of professional accounts, by username | In use since 2026-12-27. It cannot search. Only link, username and date are published. Facebook has no such access: reading other Pages needs Meta's review |
| TikTok content APIs | Creator authorization | stub adapters only | needs app review and each creator's consent |
| Xiaohongshu, private Facebook posts | Manual only | paste a link by hand | no automated collection |

## Not available
- YouTube search pages, `/feeds/videos.xml` and `/youtubei/`: disallowed by [robots.txt](https://www.youtube.com/robots.txt) (read directly).
- Discovering TikTok or Xiaohongshu posts by place without authorization.
- letsgojp.com and bring-you.info: returned 403 to our client.
- Google and Tabelog ratings: not collected.
- Google Maps place data: not used. The [Google Maps Platform terms](https://cloud.google.com/maps-platform/terms) (3.2.3, read on 2026-12-25) forbid copying business names and addresses, use with a non-Google map, and listings or directory services, also through the paid Places API. The owner may look places up by hand.
- Tabelog listings: its [terms](https://tabelog.com/help/rules/) (articles 8 and 9, read directly) prohibit copying or storing them without consent, and its site shows a bot check. We never contact it. A few places link to their Tabelog page because OpenStreetMap lists it as their website.
- Instagram, Facebook and TikTok search: needs a login, so nothing is collected from it. The site only offers visitors a search link.

YouTube policy also requires API data to be refreshed or deleted within 30 days and forbids new metrics made from it ([developer policies](https://developers.google.com/youtube/terms/developer-policies), III.E.4, read on 2027-01-01). `umamap popularity` renews titles, channel names, views and likes: one unit for 50 Shorts, so about 330 units for all. Instagram gives views and likes through Business Discovery in the same command. Meta sets no number of days, but data that is no longer needed has to go. Run it every week, then `umamap run`.

## Location data
| Source | Use | Terms |
|---|---|---|
| OpenStreetMap through Overpass | place matching, stations, opening hours | ODbL: attribution required, and a public database derived from it must be offered under ODbL. Our dataset is treated as such |
| GSI address search | Japanese address to coordinates | public endpoint with no published service guarantee; 1 request/second, cached |
| OpenFreeMap | map tiles | free, commercial use allowed, no SLA. [Terms](https://openfreemap.org/tos/) (search summary) |

The public Overpass servers were overloaded during setup (502/504). For heavier use, download a Geofabrik extract instead.

## Dataset
`pipeline/seeds/reels.json`: 713 reels (692 TikTok, 21 YouTube Shorts). 628 of them are in the published data: 621 in Japanese, 5 in English and 2 in Traditional Chinese. The others name places that wait in the review queue.

`pipeline/seeds/youtube_channels.json`: 17,062 YouTube Shorts (2026-12-25), found by `scan-channels` through the official API and written by `link-shorts`. 16,396 of them are in the local data. With both files, the local data has 5,703 places and 18,008 reels.

The first dataset came from two blogs and individual videos; it is retired.

## Competitors
| Product | What it does | Gap UmaMap targets |
|---|---|---|
| Google Maps, Tabelog | complete listings and reviews | no view by creator recommendation |
| [Popdish](https://apps.apple.com/jp/app/popdish/id1618467447) | short food videos on a map, ad-free, users post inside the app | Japanese app with its own content only |
| [Sanders Guide](https://sandersguide.com/) | restaurant maps for 42 cities, turns named restaurants in videos into lists | broad and global. The closest competitor; check its Tokyo depth |
| SASSY | swipe to build a trip list, linked to Google Maps | planning tool, Japanese audience |
| [Mapstr](https://apps.apple.com/us/app/mapstr-save-follow-places/id917288465) | personal saved map, 300 places free | empty until you fill it |
| [Beli](https://en.wikipedia.org/wiki/Beli_(app)) | rank places you have eaten at | needs an account and your own history |
| Reel importers (Pintra, ReelsMap, Eat List) | turn a shared reel into a pin | you must do the saving |

No reliable information was found on Whooods, ぐるレポ, 推しメシ or Map the Reel. Google Maps and Tabelog are described from general knowledge, not new research.

**Takeaway:** import apps start empty. UmaMap's difference is a map that is already filled, in Traditional Chinese, with every source shown.
