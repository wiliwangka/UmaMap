import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { categoryColor } from '../config'
import {
  dishName, formatDate, formatDistance, formatSeconds, formatYen, PAYMENT_KEY, RESERVATION_KEY, secondaryName, type Key,
} from '../i18n'
import { distanceM } from '../lib/geo'
import { useHours, useNow } from '../lib/hooks'
import { clock, closingClock, hoursInfo, type HoursInfo } from '../lib/hours'
import { appleWalkUrl, embedUrl, googleWalkUrl, postLink, shareUrl } from '../lib/url'
import { originPoint, useApp } from '../store/app'
import { CURRENCIES, usePrefs, useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import type { Branch, Lang } from '../types'
import { SaveButton } from './BranchList'
import { CategoryRing, Icon } from './Icon'
import { SavedFields } from './SavedFields'

const intl = (lang: Lang) => (lang === 'zh-Hant' ? 'zh-TW' : lang)

function Out({ href, children, className = 'link' }: { href: string; children: ReactNode; className?: string }) {
  return <a href={href} target="_blank" rel="noopener noreferrer" className={className}>{children}</a>
}

function Block({ title, children, note }: { title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <section className="border-t border-line py-4">
      <h3 className="h-sec mb-2">{title}</h3>
      {children}
      {note && <p className="mt-2 text-[13px] text-ink2">{note}</p>}
    </section>
  )
}

/** Station name board: the closest thing a visitor will see on arrival. */
function StationSign({ branch }: { branch: Branch }) {
  const { t } = useT()
  const ix = useApp((s) => s.ix)
  const near = branch.nearestStation
  const station = near && ix?.stations.get(near.stationId)
  if (!near || !station) return null
  const ja = station.nameJa.replace(/駅$/, '')
  return (
    <section aria-label={t('nearestStation')} className="mb-4 border border-line bg-raised pt-2.5 text-center">
      <p className="text-[12px] text-ink2">{t('nearestStation')}</p>
      <p lang="ja" className="text-[24px] leading-tight font-bold tracking-[0.18em] indent-[0.18em]">{ja}</p>
      <p className="h-5 text-[13px] text-ink2">{station.nameEn}</p>
      <div className="relative mt-1.5 h-2.5" style={{ background: categoryColor(branch.category) }}>
        <i className="absolute top-0 left-1/2 size-2.5 -translate-x-1/2 bg-raised" />
      </div>
      <p className="tnum py-1.5 text-[13px] font-semibold">{t('straight', { d: formatDistance(near.distanceM) })}</p>
    </section>
  )
}

function HoursBlock({ branch, info }: { branch: Branch; info: HoursInfo | null | 'loading' }) {
  const { t, lang } = useT()
  const oh = branch.openingHours
  if (!oh) return null
  const source: Key = oh.source === 'osm' ? 'hoursSourceOsm' : oh.source === 'post' ? 'hoursSourcePost' : 'hoursSourceOfficial'
  const day = new Intl.DateTimeFormat(intl(lang), { weekday: 'short' })
  const always = info !== 'loading' && info?.state === 'open' && !info.nextChange
  return (
    <Block title={info === 'loading' || info ? t('hours') : t('hoursUnparsed')} note={`${t(source)}, ${t('checkedOn', { d: formatDate(oh.checkedAt, lang) })}`}>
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

function Sources({ branch }: { branch: Branch }) {
  const { t, lang } = useT()
  const ix = useApp((s) => s.ix)
  const [playing, setPlaying] = useState<string | null>(null)
  if (!ix) return null
  return (
    <Block title={t('sources')}>
      <ul className="space-y-4">
        {branch.mentions.map((m, i) => {
          const post = ix.posts.get(m.postId)
          const creator = post && ix.creators.get(post.creatorId)
          if (!post || !creator) return null
          const by = creator.name || t('creatorUnnamed', { p: t(`plat_${creator.platform}`) })
          const key = `${m.postId}-${i}`
          const embed = post.embeddable && post.platform === 'youtube' ? embedUrl(post.url, m.timestampSeconds) : null
          const at = post.platform === 'youtube' ? m.timestampSeconds : null
          return (
            <li key={key} className="border-l-2 border-line pl-3">
              <p className="font-bold">{creator.url ? <Out href={creator.url}>{by}</Out> : by}
                <span className="ml-2 text-[13px] font-medium text-ink2">{t(`plat_${post.platform}`)}</span></p>
              <p lang={post.title ? (post.language ?? undefined) : undefined} className="text-[14px]">{post.title ?? <span className="text-ink2">{t(post.platform === 'youtube' ? 'untitledYoutube' : 'untitled')}</span>}</p>
              <p className="text-[13px] text-ink2">{post.publishedAt ? t('publishedOn', { d: formatDate(post.publishedAt, lang) }) : t('publishedUnknown')}</p>
              {playing === key && embed && (
                <iframe className="mt-2 aspect-video w-full border-0 bg-sunk" src={embed} title={t('playerTitle', { name: branch.nameJa })}
                  allow="autoplay; encrypted-media; picture-in-picture; fullscreen" referrerPolicy="strict-origin-when-cross-origin" />
              )}
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                {embed && (
                  <button type="button" className="btn" aria-expanded={playing === key} onClick={() => setPlaying(playing === key ? null : key)}>
                    <Icon name={playing === key ? 'close' : 'play'} size={16} />{t(playing === key ? 'closePlayer' : 'watch')}
                  </button>
                )}
                <Out href={postLink(post.url, at)} className="btn">
                  {at !== null ? t('openAt', { t: formatSeconds(at) }) : t('openPost')}<Icon name="external" size={16} />
                </Out>
              </div>
              {embed && playing !== key && <p className="mt-1 text-[12px] text-ink2">{t('watchNote')}</p>}
            </li>
          )
        })}
      </ul>
    </Block>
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
  const origin = useApp(originPoint)
  const rates = usePrefs((s) => s.rates)
  const saved = useSaved((s) => s.places[b.id])
  const now = useNow()
  const { mod, failed } = useHours(b.openingHours !== null)
  const info = useMemo(
    () => (!b.openingHours ? null : mod ? hoursInfo(mod, b.openingHours.osm, now) : failed ? null : 'loading' as const),
    [b, mod, failed, now],
  )
  const local = secondaryName(b, lang)
  const area = b.areaId ? ix?.areas.get(b.areaId)?.names[lang] : null

  // Opening a place moves reading and keyboard position to its name.
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus({ preventScroll: true }), [])

  const share = async () => {
    const url = shareUrl(location.origin, b.id)
    if ('share' in navigator && window.matchMedia('(pointer: coarse)').matches) {
      try {
        await navigator.share({ title: `${b.nameJa} | UmaMap`, url })
        return
      } catch (e) {
        if (e instanceof DOMException && e.name === 'AbortError') return
      }
    }
    await copyText(url, 'shareCopied', 'shareFailed')
  }

  const bool = (v: boolean | null, yes: Key, no: Key) => (v === null ? null : t(v ? yes : no))
  const money = (yen: number) =>
    CURRENCIES.flatMap((c) => {
      const r = rates[c]
      return r ? [new Intl.NumberFormat(intl(lang), { style: 'currency', currency: c, currencyDisplay: 'code', maximumFractionDigits: c === 'TWD' ? 0 : 2 }).format((yen / 100) * r)] : []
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
        {b.price.note && <span className="block text-[13px] text-ink2">{b.price.note}</span>}
        {pricePost && <Out href={pricePost.url} className="link block text-[13px]">{t('pricePost')}</Out>}
      </>
    )],
    ['lastOrder', b.lastOrder],
    ['reservation', b.reservation && t(RESERVATION_KEY[b.reservation])],
    ['walkIn', bool(b.walkIn, 'walkInYes', 'walkInNo')],
    ['payment', b.payment?.map((p) => t(PAYMENT_KEY[p])).join(lang === 'en' ? ', ' : '、')],
    ['solo', bool(b.soloFriendly, 'soloYes', 'soloNo')],
    ['ticketMachine', bool(b.ticketMachine, 'ticketYes', 'ticketNo')],
    ['area', area],
    ['website', b.website && <Out href={b.website}>{new URL(b.website).hostname.replace(/^www\./, '')}</Out>],
  ]
  const known = facts.filter(([, v]) => v)
  const missing: Key[] = [
    ...(b.dishes.length === 0 ? ['dishes' as const] : []),
    ...(!b.openingHours ? ['hours' as const] : []),
    ...(!b.nearestStation ? ['nearestStation' as const] : []),
    ...facts.filter(([, v]) => !v).map(([k]) => k),
  ]

  const newest = ix?.recommenders.get(b.id)?.newest
  const reasons = b.ranking.reasons.map(({ code, value }) => {
    switch (code) {
      case 'creators': return t('reasonCreators', { n: value ?? ix?.recommenders.get(b.id)?.creators.length ?? 1 })
      case 'platforms': return t('reasonPlatforms', { n: value ?? ix?.recommenders.get(b.id)?.platforms.size ?? 1 })
      // Counted from the post date, because the exported number ages with the file.
      case 'recent': return newest ? t('reasonRecent', { n: Math.max(0, Math.floor((now.getTime() - Date.parse(newest)) / 86_400_000)) }) : t('reasonRecentPlain')
      case 'verified': return t('reasonVerified')
      case 'single_source': return t('reasonSingle')
    }
  })

  return (
    <article className="px-4 pb-8 desk:px-6" aria-labelledby="detail-name">
      <header className="flex gap-3.5 pt-1 pb-4">
        <CategoryRing category={b.category} size={48} />
        <div className="min-w-0 flex-1">
          <h2 ref={heading} tabIndex={-1} id="detail-name" lang="ja" className="outline-none text-[24px] leading-tight font-bold">{b.nameJa}</h2>
          {b.branchJa && <p lang="ja" className="text-[14px] font-medium text-ink2">{b.branchJa}</p>}
          {local && <p className="text-[15px] text-ink2">{local}</p>}
          <p className="mt-1 flex flex-wrap gap-x-2.5 text-[14px]">
            <span>{t(`cat_${b.category}`)}</span>
            {b.secondaryCategories.length > 0 && <span className="text-ink2">{t('alsoServes')} {b.secondaryCategories.map((c) => t(`cat_${c}`)).join(lang === 'en' ? ', ' : '、')}</span>}
          </p>
          {info && info !== 'loading' && info.state !== 'unknown' && (
            <p className="tnum text-[14px]">
              <b className={info.state === 'open' ? 'text-open' : ''}>{t(info.state)}</b>
              {info.nextChange && <span className="ml-2 text-ink2">{t(info.state === 'open' ? 'closesAt' : 'opensAt', {
                t: (info.nextChange.toDateString() === info.week[0]?.date.toDateString() ? '' : `${new Intl.DateTimeFormat(intl(lang), { weekday: 'short' }).format(info.nextChange)} `) + clock(info.nextChange),
              })}</span>}
            </p>
          )}
          {origin && <p className="tnum text-[14px] font-semibold">{t('straight', { d: formatDistance(distanceM(origin, b)) })}</p>}
        </div>
      </header>

      <div className="mb-4">
        <p className="h-sec mb-1.5 flex items-center gap-1.5"><Icon name="walk" size={16} />{t('directions')}</p>
        <div className="flex gap-2">
          <Out href={googleWalkUrl(b.lat, b.lng)} className="btn btn-main flex-1">{t('directionsGoogle')}</Out>
          <Out href={appleWalkUrl(b.lat, b.lng)} className="btn flex-1">{t('directionsApple')}</Out>
        </div>
        <p className="mt-1.5 text-[12px] text-ink2">{t('directionsHint')}</p>
      </div>

      <StationSign branch={b} />

      <Block title={t('why')} note={t('whyNote')}>
        <ul className="space-y-1">
          {reasons.map((r) => <li key={r} className="flex gap-2"><span className="mt-[9px] size-2 shrink-0 bg-accent" />{r}</li>)}
        </ul>
      </Block>

      {b.dishes.length > 0 && (
        <Block title={t('dishes')}>
          <ul className="space-y-1.5">
            {b.dishes.map((d, i) => {
              const n = dishName(d, lang)
              return <li key={i}><span className="font-semibold">{n.main}</span>{n.ja && <span lang="ja" className="ml-2 text-[14px] text-ink2">{n.ja}</span>}</li>
            })}
          </ul>
        </Block>
      )}

      <Sources branch={b} />
      <HoursBlock branch={b} info={info} />

      <Block title={t('info')}>
        <dl className="grid grid-cols-[7.5rem_1fr] gap-x-3 gap-y-2.5">
          <dt className="text-[14px] text-ink2">{t('address')}</dt>
          <dd className="flex items-start"><span lang="ja" className="flex-1">{b.address}</span>
            <button type="button" className="icon-btn -my-2.5" aria-label={t('copyAddress')} onClick={() => void copyText(b.address, 'addressCopied', 'shareFailed')}><Icon name="copy" size={18} /></button></dd>
          {known.map(([k, v]) => (
            <div key={k} className="contents"><dt className="text-[14px] text-ink2">{t(k)}</dt><dd className="min-w-0 break-words">{v}</dd></div>
          ))}
        </dl>
        {b.reservationUrl && <Out href={b.reservationUrl} className="btn mt-3 w-full">{t('reserve')}<Icon name="external" size={16} /></Out>}
      </Block>

      {missing.length > 0 && (
        <Block title={t('unknownGroup')} note={t('unknownGroupHint')}>
          <dl className="flex flex-wrap gap-x-4 gap-y-1 text-[14px]">
            {missing.map((k) => <div key={k} className="flex gap-1.5"><dt>{t(k)}</dt><dd className="text-ink2">{t('unknown')}</dd></div>)}
          </dl>
        </Block>
      )}

      <Block title={t('verification')}>
        <p>{t(b.verification.status === 'two_sources' ? 'verifiedTwo' : 'verifiedHuman')}</p>
        <p className="text-[13px] text-ink2 first-letter:uppercase">{t('checkedOn', { d: formatDate(b.verification.checkedAt, lang) })}</p>
        {b.verification.osmUrl && <Out href={b.verification.osmUrl} className="link inline-flex min-h-11 items-center gap-1.5 text-[14px]">{t('viewOsm')}<Icon name="external" size={14} /></Out>}
      </Block>

      {saved && <Block title={t('tabSaved')}><SavedFields place={saved} /></Block>}
      <div className="flex items-center gap-2 border-t border-line pt-4">
        <button type="button" className="btn flex-1" onClick={() => void share()}><Icon name="share" size={18} />{t('share')}</button>
      </div>
    </article>
  )
}

export function DetailBar({ branch }: { branch: Branch }) {
  const { t } = useT()
  return (
    <div className="flex items-center px-1.5 desk:px-3 desk:pt-3">
      <button type="button" className="inline-flex min-h-11 items-center gap-1 rounded-md pr-3 pl-2 text-[14px] font-semibold hover:bg-sunk" onClick={() => useApp.getState().select(null)}>
        <Icon name="back" />{t('back')}
      </button>
      <span className="flex-1" />
      <SaveButton branch={branch} />
    </div>
  )
}
