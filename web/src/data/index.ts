import { pinSpots } from '../lib/geo'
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
  recommenders: Map<string, { creators: Creator[]; audiences: Set<Audience>; platforms: Set<ReelPlatform>; reels: Reel[]; newest: string | null }>
}

const byId = <T extends { id: string }>(items: T[]) => new Map(items.map((i) => [i.id, i]))

/** One from each platform first, so the few in a list entry are not all from the same one. */
function mixed(reels: Reel[]): Reel[] {
  const seen = new Set<ReelPlatform>()
  const first = reels.filter(({ post }) => !seen.has(post.platform) && seen.add(post.platform))
  return [...first, ...reels.filter((r) => !first.includes(r))]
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
    recommenders.set(b.id, {
      creators: list,
      audiences: new Set(list.flatMap((c) => c.audience ?? [])),
      platforms,
      reels: mixed([...reels.values()]),
      newest,
    })
  }
  return { data, branches: byId(data.branches), pins: pinSpots(data.branches), areas: byId(data.areas), stations: byId(data.stations), posts, creators, recommenders }
}
