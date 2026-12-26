import type { Reel } from '../data'
import type { Lang } from '../types'

/** Traditional, Simplified and Cantonese count as one language here: who reads one usually looks for all of them. */
export const reelGroup = (code: string | null): string | null => {
  const base = code?.split('-')[0]?.toLowerCase() || null
  return base === 'yue' ? 'zh' : base
}

/** Reels in a language that was asked for come first, else those in the reader's own. The order is kept otherwise. */
export function readable(reels: Reel[], asked: readonly string[], lang: Lang): Reel[] {
  const wanted = new Set(asked.length > 0 ? asked : [reelGroup(lang)])
  const fits = (r: Reel) => wanted.has(reelGroup(r.post.language))
  return [...reels.filter(fits), ...reels.filter((r) => !fits(r))]
}
