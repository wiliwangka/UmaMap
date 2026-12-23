import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import { AREA } from '../config'
import { formatDate, formatDistance, secondaryName, type Key } from '../i18n'
import { distanceM } from '../lib/geo'
import { useHours, useNow } from '../lib/hooks'
import { hoursInfo } from '../lib/hours'
import { hostName, osmUrl, videoQuery } from '../lib/url'
import { originPoint, useApp } from '../store/app'
import { useT } from '../store/prefs'
import type { AreaPlace } from '../types'
import { AreaVideos, Directions, Facts, FindVideos, HoursBlock, Out } from './Detail'
import { Icon } from './Icon'

/** Category when known, otherwise the broad kind from OpenStreetMap. */
export const placeType = (p: AreaPlace): Key => (p.category ? `cat_${p.category}` : p.kind ? `kind_${p.kind}` : 'unknown')

/** A place from the area list. Nobody checked it, so it says that first and never shows a ranking. */
export function PlaceDetail({ place: p }: { place: AreaPlace }) {
  const { t, lang } = useT()
  const origin = useApp(originPoint)
  const sourceDate = useApp((s) => s.area?.data.sourceDate)
  const now = useNow()
  const { mod, failed } = useHours(p.openingHours !== null)
  const info = useMemo(
    () => (!p.openingHours ? null : mod ? hoursInfo(mod, p.openingHours.osm, now) : failed ? null : 'loading' as const),
    [p, mod, failed, now],
  )
  const local = secondaryName(p, lang)
  const osm = osmUrl(p.id)
  const name = AREA.names[lang]

  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus({ preventScroll: true }), [])

  const link = (url: string | null, text = url && hostName(url)): ReactNode => url && <Out href={url}>{text}</Out>
  const path = (url: string | null) => url && hostName(url) + new URL(url).pathname.replace(/\/$/, '')
  const facts: [Key, ReactNode][] = [
    ['website', link(p.website)],
    ['plat_instagram', link(p.instagram, path(p.instagram))],
    ['plat_facebook', link(p.facebook, path(p.facebook))],
  ]
  const missing: Key[] = [
    ...(!p.address ? ['address' as const] : []), ...(!p.openingHours ? ['hours' as const] : []), ...(!p.website ? ['website' as const] : []),
  ]

  return (
    <article className="px-4 pb-8 desk:px-6" aria-labelledby="detail-name">
      <header className="pt-1 pb-4">
        <h2 ref={heading} tabIndex={-1} id="detail-name" lang="ja" className="outline-none text-[24px] leading-tight font-bold">{p.nameJa}</h2>
        {p.branchJa && <p lang="ja" className="text-[14px] font-medium text-ink2">{p.branchJa}</p>}
        {local && <p className="text-[15px] text-ink2">{local}</p>}
        <p className="mt-1 text-[14px]">{t(placeType(p))}</p>
        <p className="tnum text-[14px]">{t('placeDistance', { name, d: formatDistance(p.distanceM) })}</p>
        {origin && <p className="tnum text-[14px] font-semibold">{t('straight', { d: formatDistance(distanceM(origin, p)) })}</p>}
      </header>

      <div role="note" className="mb-4 border border-dashed border-ink2 px-3 py-2.5 text-[14px]">
        <p>{t(p.videos.length > 0 ? 'placeOnlyVideos' : 'placeUnverified')}</p>
        {sourceDate && <p className="mt-1 text-[13px] text-ink2 first-letter:uppercase">{t('osmDate', { d: formatDate(sourceDate, lang) })}</p>}
        {osm && <Out href={osm} className="link -mb-2.5 inline-flex min-h-11 items-center gap-1.5">{t('viewOsm')}<Icon name="external" size={14} /></Out>}
      </div>

      <Directions at={p} />

      <AreaVideos title="placeVideos" videos={p.videos} />
      <FindVideos query={videoQuery(p.nameJa, p.branchJa, AREA.searchName)} />
      <HoursBlock hours={p.openingHours} info={info} dated="osmDate" />
      <Facts address={p.address} known={facts.filter(([, v]) => v)} missing={missing} />
    </article>
  )
}
