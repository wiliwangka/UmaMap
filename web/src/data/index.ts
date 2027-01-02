import { pinSpots } from '../lib/geo'
import { reelGroup } from '../lib/reelLang'
import type { Area, Audience, Branch, Creator, Dataset, LatLng, Post, ReelPlatform, Station } from '../types'

export interface Reel { post: Post; creator: Creator }

/** Lookup tables derived once per dataset. */
export interface Indexed {
  data: Dataset
  branches: Map<string, Branch>
  /** Where each branch is drawn on the map, by id. */
  pins: Map<string, LatLng>
  areas: Map<string, Area>
  stations: Map<string, Station>
  posts: Map<string, Post>
  creators: Map<string, Creator>
  /** Distinct facts about who recommended a branch. */
  recommenders: Map<string, { creators: Creator[]; audiences: Set<Audience>; platforms: Set<ReelPlatform>; languages: Set<string>; reels: Reel[]; listed: Reel[]; newest: string | null }>
}

const byId = <T extends { id: string }>(items: T[]) => new Map(items.map((i) => [i.id, i]))

/** One from each platform and then one from each creator come before anybody's second. */
function mixed(ordered: Reel[]): Reel[] {
  const seen = new Set<string>()
  const first = ordered.filter(({ post }) => !seen.has(post.platform) && seen.add(post.platform))
  first.forEach(({ creator }) => seen.add(creator.id))
  const second = ordered.filter((r) => !seen.has(r.creator.id) && seen.add(r.creator.id))
  const used = new Set([...first, ...second])
  return [...used, ...ordered.filter((r) => !used.has(r))]
}

export function indexDataset(data: Dataset): Indexed {
  const posts = byId(data.posts)
  const creators = byId(data.creators)
  const recommenders: Indexed['recommenders'] = new Map()
  for (const b of data.branches) {
    const found = new Map<string, Creator>()
    const platforms = new Set<ReelPlatform>()
    let newest: string | null = null
    const reels = new Map<string, Reel>()
    for (const m of b.mentions) {
      const post = posts.get(m.postId)
      const creator = post && creators.get(post.creatorId)
      if (!creator) continue
      found.set(creator.id, creator)
      platforms.add(post.platform)
      reels.set(post.id, { post, creator })
      if (post.publishedAt && (!newest || Date.parse(post.publishedAt) > Date.parse(newest))) newest = post.publishedAt
    }
    const list = [...found.values()]
    const ordered = [...reels.values()]
    const listed = mixed(ordered)
    recommenders.set(b.id, {
      creators: list,
      audiences: new Set(list.flatMap((c) => c.audience ?? [])),
      platforms,
      languages: new Set([...reels.values()].flatMap(({ post }) => reelGroup(post.language) ?? [])),
      // An opened place shows the most popular first. A list entry has room for two, so it shows two platforms.
      reels: data.popularityCheckedAt ? ordered : listed,
      listed,
      newest,
    })
  }
  return { data, branches: byId(data.branches), pins: pinSpots(data.branches), areas: byId(data.areas), stations: byId(data.stations), posts, creators, recommenders }
}
