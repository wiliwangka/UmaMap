import type { ReactNode } from 'react'

export function Out({ href, children, className = 'link', label }: { href: string; children: ReactNode; className?: string; label?: string }) {
  return <a href={href} target="_blank" rel="noopener noreferrer" aria-label={label} className={className}>{children}</a>
}

/** A link in a line of facts. It is 45px tall for fingers, without pushing the facts apart. */
export const factLink = 'link -my-[5px] inline-block min-w-11 max-w-full py-[11px]'

export function Block({ title, children, note }: { title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <section className="border-t border-line py-4">
      <h3 className="h-sec mb-2">{title}</h3>
      {children}
      {note && <p className="mt-2 text-[13px] text-ink2">{note}</p>}
    </section>
  )
}
