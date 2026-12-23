import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import { categoryColor } from '../config'
import { extraVideos } from '../data/area'
import {
  daysSince, dishName, formatDate, formatDistance, formatYen, intlLocale, joinList, PAYMENT_KEY, placeName, RESERVATION_KEY, type Key, type PlaceName,
} from '../i18n'
import { distanceM } from '../lib/geo'
import { useHours, useNow } from '../lib/hooks'
import { clock, closingClock, hoursInfo, type HoursInfo } from '../lib/hours'
import { appleWalkUrl, googleWalkUrl, hostName, shareUrl, videoQuery } from '../lib/url'
import { originPoint, useApp } from '../store/app'
import { CURRENCIES, usePrefs, useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import type { Branch, LatLng } from '../types'
import { Block, factLink, Out } from './Block'
import { SaveButton } from './BranchList'
import { CategoryRing, Icon } from './Icon'
import { AreaReels, FindReels, Reels } from './Reels'
import { SavedFields } from './SavedFields'

/** The lines under a place's main name. */
export function NameLines({ name }: { name: PlaceName }) {
  return (
    <>
      {name.branch && <p lang="ja" className="text-[14px] font-medium text-ink2">{name.branch}</p>}
      {name.other && <p lang={name.otherLang} className="text-[15px] text-ink2">{name.other}</p>}
    </>
  )
}

/** Station name board: the closest thing a visitor will see on arrival. */
function StationSign({ branch }: { branch: Branch }) {
  const { t, lang } = useT()
  const ix = useApp((s) => s.ix)
  const near = branch.nearestStation
  const station = near && ix?.stations.get(near.stationId)
  if (!near || !station) return null
  const ja = <span lang="ja" className="inline-block indent-[0.18em] tracking-[0.18em]">{station.nameJa.replace(/駅$/, '')}</span>
  const en = station.nameEn && <span lang="en">{station.nameEn}</span>
  const first = lang === 'en' && en ? en : ja
  return (
    <section aria-label={t('nearestStation')} className="mb-4 border border-line bg-raised pt-2.5 text-center">
      <p className="text-[12px] text-ink2">{t('nearestStation')}</p>
      <p className="px-2 text-[24px] leading-tight font-bold">{first}</p>
      <p className="min-h-5 text-[13px] text-ink2">{first === ja ? en : ja}</p>
      <div className="relative mt-1.5 h-2.5" style={{ background: categoryColor(branch.category) }}>
        <i className="absolute top-0 left-1/2 size-2.5 -translate-x-1/2 bg-raised" />
      </div>
      <p className="tnum py-1.5 text-[13px] font-semibold">{t('straight', { d: formatDistance(near.distanceM) })}</p>
    </section>
  )
}

/** `dated` says what the date next to the source means. */
export function HoursBlock({ hours: oh, info, dated = 'checkedOn' }: { hours: Branch['openingHours']; info: HoursInfo | null | 'loading'; dated?: Key }) {
  const { t, lang } = useT()
  if (!oh) return null
  const source: Key = oh.source === 'osm' ? 'hoursSourceOsm' : oh.source === 'post' ? 'hoursSourcePost' : 'hoursSourceOfficial'
  const day = new Intl.DateTimeFormat(intlLocale(lang), { weekday: 'short' })
  const always = info !== 'loading' && info?.state === 'open' && !info.nextChange
  return (
    <Block title={info === 'loading' || info ? t('hours') : t('hoursUnparsed')} note={t('hoursNote', { source: t(source), date: t(dated, { d: formatDate(oh.checkedAt, lang) }) })}>
      {info === 'loading' ? <p className="text-ink2">{t('hoursLoading')}</p>
        : !info ? <code className="text-[14px] break-words">{oh.osm}</code>
          : always ? <p>{t('open24')}</p> : (
            <table className="tnum w-full text-[14px]">
              <tbody>
                {info.week.map((d, i) => (
                  <tr key={i} className={i === 0 ? 'font-bold' : ''}>
                    <th scope="row" className="w-24 py-0.5 text-left align-top font-[inherit]">{day.format(d.date)}{i === 0 && ` (${t('today')})`}</th>
                    <td>{d.intervals.length === 0 ? <span className="text-ink2">{t('dayClosed')}</span>
                      : d.intervals.map((v) => <span key={v.from.getTime()} className="mr-3 inline-block">{clock(v.from)}–{closingClock(v.to)}</span>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
    </Block>
  )
}

export function Directions({ at }: { at: LatLng }) {
  const { t } = useT()
  return (
    <div className="mb-4 border-t border-line pt-4">
      <p className="h-sec mb-1.5 flex items-center gap-1.5"><Icon name="walk" size={16} />{t('directions')}</p>
      <div className="flex gap-2">
        <Out href={googleWalkUrl(at.lat, at.lng)} className="btn flex-1">{t('directionsGoogle')}</Out>
        <Out href={appleWalkUrl(at.lat, at.lng)} className="btn flex-1">{t('directionsApple')}</Out>
      </div>
      <p className="mt-1.5 text-[12px] text-ink2">{t('directionsHint')}</p>
    </div>
  )
}

/** Labelled facts, then the names of those nobody has told us. */
export function Facts({ address, known, missing, children }: { address: string | null; known: [Key, ReactNode][]; missing: Key[]; children?: ReactNode }) {
  const { t } = useT()
  return (
    <>
      {(address || known.length > 0) && (
        <Block title={t('info')}>
          <dl className="grid grid-cols-[7.5rem_1fr] gap-x-3 gap-y-2.5">
            {address && (
              <>
                <dt className="text-[14px] text-ink2">{t('address')}</dt>
                <dd className="flex items-start"><span lang="ja" className="flex-1">{address}</span>
                  <button type="button" className="icon-btn -my-2.5" aria-label={t('copyAddress')} onClick={() => void copyText(address, 'addressCopied', 'shareFailed')}><Icon name="copy" size={18} /></button></dd>
              </>
            )}
            {known.map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-[14px] text-ink2">{t(k)}</dt><dd className="min-w-0 break-words">{v}</dd></div>
            ))}
          </dl>
          {children}
        </Block>
      )}
      {missing.length > 0 && (
        <Block title={t('unknownGroup')} note={t('unknownGroupHint')}>
          <dl className="flex flex-wrap gap-x-4 gap-y-1 text-[14px]">
            {missing.map((k) => <div key={k} className="flex gap-1.5"><dt>{t(k)}</dt><dd className="text-ink2">{t('unknown')}</dd></div>)}
          </dl>
        </Block>
      )}
    </>
  )
}

export async function copyText(text: string, done: Key, failed: Key) {
  const { notify } = useApp.getState()
  try {
    await navigator.clipboard.writeText(text)
    notify(done)
  } catch {
    notify(failed)
  }
}

export function Detail({ branch: b }: { branch: Branch }) {
  const { t, lang } = useT()
  const ix = useApp((s) => s.ix)
  const around = useApp((s) => (s.areaOn ? s.area : null))
  const extras = useMemo(() => (around && ix ? extraVideos(around, b, ix.posts) : []), [around, b, ix])
  const origin = useApp(originPoint)
  const rates = usePrefs((s) => s.rates)
  const saved = useSaved((s) => s.places[b.id])
  const now = useNow()
  const { mod, failed } = useHours(b.openingHours !== null)
  const info = useMemo(
    () => (!b.openingHours ? null : mod ? hoursInfo(mod, b.openingHours.osm, now) : failed ? null : 'loading' as const),
    [b, mod, failed, now],
  )
  const name = placeName(b, lang)
  const area = b.areaId ? ix?.areas.get(b.areaId)?.names[lang] : null

  // Opening a place moves reading and keyboard position to its name.
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus({ preventScroll: true }), [])

  const bool = (v: boolean | null, yes: Key, no: Key) => (v === null ? null : t(v ? yes : no))
  const money = (yen: number) =>
    CURRENCIES.flatMap((c) => {
      const r = rates[c]
      return r ? [new Intl.NumberFormat(intlLocale(lang), { style: 'currency', currency: c, currencyDisplay: 'code', maximumFractionDigits: c === 'TWD' ? 0 : 2 }).format((yen / 100) * r)] : []
    })
  const approx = b.price ? CURRENCIES.flatMap((_, i) => {
    const lo = b.price && money(b.price.minJpy)[i]
    const hi = b.price?.maxJpy ? money(b.price.maxJpy)[i] : null
    return lo ? [t('approx', { v: hi ? `${lo} – ${hi}` : lo })] : []
  }) : []
  const pricePost = b.price ? ix?.posts.get(b.price.postId) : null

  const facts: [Key, ReactNode][] = [
    ['price', b.price && (
      <>
        <span className="tnum">{b.price.maxJpy && b.price.maxJpy !== b.price.minJpy
          ? t('priceRange', { a: formatYen(b.price.minJpy), b: formatYen(b.price.maxJpy) }) : t('priceFrom', { a: formatYen(b.price.minJpy) })}</span>
        {approx.map((a) => <span key={a} className="tnum block text-[13px] text-ink2">{a}</span>)}
        {/* The notes are only written in Chinese, and the label says so in the other languages. */}
        {b.price.note && <span className="block text-[13px] text-ink2">{t('priceNote')}<span lang="zh-Hant">{b.price.note}</span></span>}
        {pricePost && <Out href={pricePost.url} className="link flex min-h-11 items-center text-[13px]">{t('pricePost')}</Out>}
      </>
    )],
    ['lastOrder', b.lastOrder],
    ['reservation', b.reservation && t(RESERVATION_KEY[b.reservation])],
    ['walkIn', bool(b.walkIn, 'walkInYes', 'walkInNo')],
    ['payment', b.payment && joinList(b.payment.map((p) => t(PAYMENT_KEY[p])), lang)],
    ['solo', bool(b.soloFriendly, 'soloYes', 'soloNo')],
    ['ticketMachine', bool(b.ticketMachine, 'ticketYes', 'ticketNo')],
    ['area', area],
    ['website', b.website && <Out href={b.website} className={factLink}>{hostName(b.website)}</Out>],
  ]
  const missing: Key[] = [
    ...(b.dishes.length === 0 ? ['dishes' as const] : []),
    ...(!b.openingHours ? ['hours' as const] : []),
    ...(!b.nearestStation ? ['nearestStation' as const] : []),
    ...facts.filter(([, v]) => !v).map(([k]) => k),
  ]

  // Numbers are counted here, from the reels that are shown. The exported ones can include a refused reel, and days go by.
  const from = ix?.recommenders.get(b.id)
  const creators = from?.creators.length ?? 0
  const platforms = from?.platforms.size ?? 0
  const days = from?.newest ? daysSince(from.newest, now) : null
  const compared = b.verification.status === 'two_sources'
  const reasons = new Set(b.ranking.reasons.flatMap(({ code }) => {
    switch (code) {
      case 'creators':
      case 'single_source': return creators > 1 ? t('reasonCreators', { n: creators }) : t('reasonSingle')
      case 'platforms': return platforms > 1 ? t('reasonPlatforms', { n: platforms }) : []
      case 'recent': return days === null ? [] : days === 0 ? t('reasonToday') : t('reasonRecent', { n: days })
      case 'verified': return t(compared ? 'reasonVerified' : 'verifiedHuman')
    }
  }))

  return (
    <article className="px-4 pb-8 desk:px-6" aria-labelledby="detail-name">
      <header className="flex gap-3.5 pt-1 pb-4">
        <CategoryRing category={b.category} size={48} />
        <div className="min-w-0 flex-1">
          <h2 ref={heading} tabIndex={-1} id="detail-name" lang={name.mainLang} className="outline-none text-[24px] leading-tight font-bold">{name.main}</h2>
          <NameLines name={name} />
          <p className="mt-1 flex flex-wrap gap-x-2.5 text-[14px]">
            <span>{t(`cat_${b.category}`)}</span>
            {b.secondaryCategories.length > 0 && <span className="text-ink2">{t('alsoServes')} {joinList(b.secondaryCategories.map((c) => t(`cat_${c}`)), lang)}</span>}
          </p>
          {info && info !== 'loading' && info.state !== 'unknown' && (
            <p className="tnum text-[14px]">
              <b className={info.state === 'open' ? 'text-open' : ''}>{t(info.state)}</b>
              {info.nextChange && <span className="ml-2 text-ink2">{t(info.state === 'open' ? 'closesAt' : 'opensAt', {
                t: (info.nextChange.toDateString() === info.week[0]?.date.toDateString() ? '' : `${new Intl.DateTimeFormat(intlLocale(lang), { weekday: 'short' }).format(info.nextChange)} `) + clock(info.nextChange),
              })}</span>}
            </p>
          )}
          {origin && <p className="tnum text-[14px] font-semibold">{t('straight', { d: formatDistance(distanceM(origin, b)) })}</p>}
        </div>
      </header>

      <Reels branch={b} />
      <AreaReels title="extraVideos" videos={extras} />

      <Directions at={b} />

      <StationSign branch={b} />

      <Block title={t('why')} note={t('whyNote')}>
        <ul className="space-y-1">
          {[...reasons].map((r) => <li key={r} className="flex gap-2"><span className="mt-[9px] size-2 shrink-0 bg-accent" />{r}</li>)}
        </ul>
      </Block>

      {b.dishes.length > 0 && (
        <Block title={t('dishes')}>
          <ul className="space-y-1.5">
            {b.dishes.map((d, i) => {
              const n = dishName(d, lang)
              return <li key={i}><span lang={n.mainLang} className="font-semibold">{n.main}</span>{n.ja && <span lang="ja" className="ml-2 text-[14px] text-ink2">{n.ja}</span>}</li>
            })}
          </ul>
        </Block>
      )}

      <FindReels query={videoQuery(b.nameJa, b.branchJa, (b.areaId ? ix?.areas.get(b.areaId)?.names.ja : null) ?? null)} />
      <HoursBlock hours={b.openingHours} info={info} dated={b.openingHours?.source === 'osm' ? 'osmDate' : 'checkedOn'} />

      <Facts address={b.address} known={facts.filter(([, v]) => v)} missing={missing}>
        {b.reservationUrl && <Out href={b.reservationUrl} className="btn mt-3 w-full">{t('reserve')}<Icon name="external" size={16} /></Out>}
      </Facts>

      <Block title={t('verification')}>
        <p>{t(compared ? 'verifiedTwo' : 'verifiedHuman')}</p>
        {!compared && !b.verification.osmUrl && <p>{t('pinHuman')}</p>}
        {/* Without a person, this is the date of the OpenStreetMap data. */}
        <p className="text-[13px] text-ink2 first-letter:uppercase">{t(compared ? 'osmDate' : 'approvedOn', { d: formatDate(b.verification.checkedAt, lang) })}</p>
        {b.verification.osmUrl && <Out href={b.verification.osmUrl} className="link inline-flex min-h-11 items-center gap-1.5 text-[14px]">{t('viewOsm')}<Icon name="external" size={14} /></Out>}
      </Block>

      {saved && <Block title={t('tabSaved')}><SavedFields place={saved} /></Block>}
    </article>
  )
}

function ShareButton({ branch: b }: { branch: Branch }) {
  const { t, lang } = useT()
  const share = async () => {
    const url = shareUrl(location.origin, b.id)
    if ('share' in navigator && window.matchMedia('(pointer: coarse)').matches) {
      try {
        await navigator.share({ title: `${placeName(b, lang).main} | UmaMap`, url })
        return
      } catch (e) {
        if (e instanceof DOMException && e.name === 'AbortError') return
      }
    }
    await copyText(url, 'shareCopied', 'shareFailed')
  }
  return <button type="button" className="icon-btn text-ink2" aria-label={t('share')} title={t('share')} onClick={() => void share()}><Icon name="share" /></button>
}

/** `branch` is left out for places from the area list, which cannot be saved or shared from here. */
export function DetailBar({ branch }: { branch: Branch | null }) {
  const { t } = useT()
  return (
    <div className="flex items-center px-1.5 desk:px-3 desk:pt-3">
      <button type="button" className="inline-flex min-h-11 items-center gap-1 rounded-md pr-3 pl-2 text-[14px] font-semibold hover:bg-sunk" onClick={() => useApp.getState().select(null)}>
        <Icon name="back" />{t('back')}
      </button>
      <span className="flex-1" />
      {branch && <><ShareButton branch={branch} /><SaveButton branch={branch} /></>}
    </div>
  )
}
