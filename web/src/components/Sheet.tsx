import { useEffect, useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { useApp, type Snap } from '../store/app'
import { useT } from '../store/prefs'

const PEEK = 148
const ORDER: Snap[] = ['peek', 'half', 'full']

function heights(): Record<Snap, number> {
  const h = window.innerHeight
  return { peek: PEEK, half: Math.round(h * 0.5), full: h - 60 }
}

/** Bottom sheet for small screens. Drag the header, or use the handle with arrow keys or a tap. */
export function Sheet({ label, header, children }: { label: string; header: ReactNode; children: ReactNode }) {
  const { t } = useT()
  const snap = useApp((s) => s.snap)
  const set = useApp((s) => s.set)
  const el = useRef<HTMLElement>(null)
  const drag = useRef<object | null>(null)

  useEffect(() => {
    const apply = () => {
      if (!el.current) return
      const all = heights()
      el.current.style.height = `${all[snap]}px`
      document.documentElement.style.setProperty('--sheet', `${Math.min(all[snap], all.half)}px`)
    }
    apply()
    window.addEventListener('resize', apply)
    return () => {
      window.removeEventListener('resize', apply)
      document.documentElement.style.setProperty('--sheet', '0px')
    }
  }, [snap])

  const start = (e: PointerEvent) => {
    if (!el.current || drag.current || (e.pointerType === 'mouse' && e.button !== 0)) return
    const d = { y: e.clientY, h: el.current.offsetHeight, moved: false, lastY: e.clientY, lastT: e.timeStamp, v: 0 }
    drag.current = d

    // Listening on the window keeps a fast flick from outrunning the header.
    const move = (ev: globalThis.PointerEvent) => {
      if (ev.pointerId !== e.pointerId || !el.current) return
      const dy = d.y - ev.clientY
      if (!d.moved && Math.abs(dy) < 6) return
      d.moved = true
      el.current.style.transition = 'none'
      const dt = ev.timeStamp - d.lastT
      if (dt > 0) d.v = (d.lastY - ev.clientY) / dt
      d.lastY = ev.clientY
      d.lastT = ev.timeStamp
      el.current.style.height = `${Math.max(PEEK - 24, Math.min(heights().full, d.h + dy))}px`
    }
    const end = (ev: globalThis.PointerEvent) => {
      if (ev.pointerId !== e.pointerId) return
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', end)
      window.removeEventListener('pointercancel', end)
      drag.current = null
      if (!d.moved || !el.current) return
      // Letting go over a button must not press it.
      const swallow = (c: MouseEvent) => {
        c.stopPropagation()
        c.preventDefault()
      }
      window.addEventListener('click', swallow, { capture: true, once: true })
      setTimeout(() => window.removeEventListener('click', swallow, { capture: true }), 0)

      el.current.style.transition = ''
      const all = heights()
      const flick = ev.timeStamp - d.lastT < 80 ? Math.max(-250, Math.min(250, d.v * 180)) : 0
      const h = el.current.offsetHeight + flick
      const next = ORDER.reduce((best, s) => (Math.abs(all[s] - h) < Math.abs(all[best] - h) ? s : best))
      el.current.style.height = `${all[next]}px`
      set({ snap: next })
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', end)
    window.addEventListener('pointercancel', end)
  }
  const step = (by: number) => set({ snap: ORDER[Math.max(0, Math.min(2, ORDER.indexOf(snap) + by))] ?? 'half' })
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
    e.preventDefault()
    step(e.key === 'ArrowUp' ? 1 : -1)
  }

  return (
    <section ref={el} aria-label={label} data-snap={snap}
      className="absolute inset-x-0 bottom-0 z-20 flex flex-col rounded-t-xl border-t border-line bg-paper shadow-float transition-[height] duration-300 ease-out">
      <div className="shrink-0 touch-none" onPointerDown={start}>
        <button type="button" className="group flex h-7 w-full items-center justify-center outline-none" onClick={() => step(snap === 'full' ? -1 : 1)}
          onKeyDown={onKey} aria-expanded={snap !== 'peek'} aria-label={`${snap === 'full' ? t('sheetCollapse') : t('sheetExpand')} (${t('sheetHandle')})`}>
          <span className="h-1 w-9 rounded-full bg-ink2/50 outline-offset-4 outline-accent group-focus-visible:outline-3" />
        </button>
        {header}
      </div>
      <div data-scroller {...(snap === 'peek' ? { onPointerDown: start } : {})}
        onFocus={(e) => { if (snap === 'peek' && e.target.matches(':focus-visible')) step(1) }}
        className={`relative min-h-0 flex-1 overscroll-contain pb-[env(safe-area-inset-bottom)] ${snap === 'peek' ? 'touch-none overflow-hidden' : 'overflow-y-auto'}`}>
        {children}
      </div>
    </section>
  )
}
