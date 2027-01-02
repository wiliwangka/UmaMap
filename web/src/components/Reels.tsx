import { useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { Reel } from '../data'
import { formatDate, languageName, placeName, reelPlatform, shortLanguage, type Key } from '../i18n'
import { readable, reelGroup } from '../lib/reelLang'
import { videoSearchUrl } from '../lib/url'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import type { AreaVideo, Branch, ReelPlatform } from '../types'
import { Block, Out } from './Block'
import { Icon } from './Icon'

const NONE: Reel[] = []
/** In the order in which the reader can use them. */
function useReels(branch: Branch, which: 'reels' | 'listed'): Reel[] {
  const { lang } = useT()
  const reels = useApp((s) => s.ix?.recommenders.get(branch.id)?.[which]) ?? NONE
  const asked = useApp((s) => s.filters.languages)
  return useMemo(() => readable(reels, asked, lang), [reels, asked, lang])
}

const LABEL = 'shrink-0 rounded-[3px] border border-line px-1 text-ink'

/** Links in a list entry. A third would leave no room for the creator's name on a 360 px phone. */
const LISTED = 2

/** Goes beside the entry's button, never inside it: each link opens the reel, not the place. */
export function ReelLinks({ branch }: { branch: Branch }) {
  const { t, lang } = useT()
  const reels = useReels(branch, 'listed')
  const shown = reels.slice(0, LISTED)
  const more = reels.length - shown.length
  return (
    <ul aria-label={t('sources')} className="flex flex-wrap gap-x-2 pr-4 pb-1.5 pl-[47px] desk:pr-5 desk:pl-[51px]">
      {shown.map(({ post, creator }) => {
        const p = reelPlatform(post.platform, t)
        const group = reelGroup(post.language)
        const spoken = post.language && languageName(post.language, lang)
        const by = creator.name || t('creatorUnnamed', { p: t(`plat_${post.platform}`) })
        return (
          <li key={post.id} className="max-w-[180px] flex-auto">
            <Out href={post.url}
              className="group/reel flex min-h-11 items-center gap-[5px] text-[12px] leading-[1.3] -outline-offset-2!">
              <Icon name={post.platform} size={18} />
              <span className="min-w-0 flex-1">
                <span className="block font-['Helvetica_Neue',system-ui,sans-serif] text-[11px] font-bold whitespace-nowrap">{p}</span>{' '}
                {/* The platform name alone sets the width, and the label and the creator use what there is. */}
                <span className="flex w-0 min-w-full items-center gap-1">
                  {group && spoken && (
                    <span data-testid="reel-language" className={`${LABEL} text-[10px] leading-[1.35] font-bold`}>
                      <span aria-hidden="true">{shortLanguage(group, lang)}</span><span className="sr-only">{t('reelLanguage', { l: spoken })}</span>
                    </span>
                  )}{' '}
                  <span className="min-w-0 truncate text-ink2 underline decoration-line underline-offset-2 group-hover/reel:decoration-accent">{by}</span>
                </span>
              </span>
            </Out>
          </li>
        )
      })}
      {more > 0 && (
        <li>
          <button type="button" aria-label={t('moreReels', { n: more, name: placeName(branch, lang).main })} onClick={() => useApp.getState().select(branch.id)}
            className="tnum min-h-11 min-w-11 text-right text-[13px] font-bold -outline-offset-2!">+{more}</button>
        </li>
      )}
    </ul>
  )
}

interface ItemProps { platform: ReelPlatform; url: string; title: string | null; by: string | null; byUrl: string | null; language?: string | null; publishedAt?: string | null }
function ReelItem({ platform, url, title, by, byUrl, language = null, publishedAt = null }: ItemProps) {
  const { t, lang } = useT()
  const p = reelPlatform(platform, t)
  const name = by || t('creatorUnnamed', { p: t(`plat_${platform}`) })
  const spoken = language && languageName(language, lang)
  return (
    <li className="flex gap-3">
      <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md bg-ink text-paper"><Icon name={platform} size={20} /></span>
      <div className="min-w-0 flex-1">
        <p className="font-bold break-words">{byUrl ? <Out href={byUrl} className="link -my-[11px] inline-block max-w-full min-w-11 py-[11px]">{name}</Out> : name}</p>
        <p className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[13px] text-ink2">
          <span data-testid="platform" className="font-semibold text-ink">{p}</span>
          {spoken && <span data-testid="reel-language" className={`${LABEL} text-[12px] font-semibold`}>{t('reelLanguage', { l: spoken })}</span>}
          {publishedAt && <span>{t('publishedOn', { d: formatDate(publishedAt, lang) })}</span>}
        </p>
        {/* An empty lang says that the language is not known. */}
        {title && <p lang={language ?? ''} className="mt-0.5 line-clamp-3 text-[14px] break-words">{title}</p>}
        <Out href={url} className="btn btn-main mt-1.5">{t('watchOn', { p })}<Icon name="external" size={16} /></Out>
      </div>
    </li>
  )
}

/** Some places have dozens. */
const AT_FIRST = 8

export function Reels({ branch }: { branch: Branch }) {
  const { t } = useT()
  const [all, setAll] = useState(false)
  const reels = useReels(branch, 'reels')
  const list = useRef<HTMLUListElement>(null)
  const showAll = () => {
    flushSync(() => setAll(true))
    // Reading goes on at the first new reel, because the button is gone.
    list.current?.children[AT_FIRST]?.querySelector('a')?.focus()
  }
  return (
    <Block title={t('sources')}>
      <ul ref={list} className="space-y-4">
        {(all ? reels : reels.slice(0, AT_FIRST)).map(({ post, creator }) => (
          <ReelItem key={post.id} platform={post.platform} url={post.url} title={post.title} language={post.language} publishedAt={post.publishedAt} by={creator.name} byUrl={creator.url} />
        ))}
      </ul>
      {!all && reels.length > AT_FIRST && (
        <button type="button" onClick={showAll} className="btn mt-4 w-full">{t('allReels', { n: reels.length })}</button>
      )}
    </Block>
  )
}

/** Reels from the area file. They show that somebody covered the place, and nothing more. */
export function AreaReels({ title, videos }: { title: Key; videos: AreaVideo[] }) {
  const { t } = useT()
  if (videos.length === 0) return null
  return (
    <Block title={t(title)} note={t('placeVideosNote')}>
      <ul className="space-y-4">
        {videos.map((v) => <ReelItem key={v.url} platform={v.platform} url={v.url} title={v.title} by={v.creator} byUrl={v.creatorUrl} />)}
      </ul>
    </Block>
  )
}

/** Searches on the platforms. Nothing is contacted before a link is opened. */
export function FindReels({ query }: { query: string }) {
  const { t } = useT()
  // The words are Japanese in every language, so they are marked as such.
  const [before, after] = t('findVideosNote').split('{q}')
  return (
    <Block title={t('findVideos')} note={<>{before}<span lang="ja">{query}</span>{after}</>}>
      <ul className="grid grid-cols-2 gap-2">
        {(['tiktok', 'instagram', 'youtube', 'facebook'] as const).map((p) => (
          <li key={p}><Out href={videoSearchUrl(p, query)} className="btn w-full px-2!" label={t('findOn', { p: t(`plat_${p}`) })}><Icon name={p} size={18} />{t(`plat_${p}`)}</Out></li>
        ))}
      </ul>
    </Block>
  )
}
