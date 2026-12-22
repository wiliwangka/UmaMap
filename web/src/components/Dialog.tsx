import { useEffect, useId, useRef, type ReactNode } from 'react'
import { useT } from '../store/prefs'
import { Icon } from './Icon'

interface Props { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }

/** Native modal dialog: focus trap, Escape and inert background come from the browser. */
export function Dialog({ title, onClose, children, footer }: Props) {
  const { t } = useT()
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  // Safari does not focus a button when it is clicked, so buttons that open a dialog focus themselves.
  useEffect(() => {
    const d = ref.current
    const opener = document.activeElement
    if (d && !d.open) d.showModal()
    return () => {
      d?.close()
      if (opener instanceof HTMLElement) opener.focus()
    }
  }, [])
  return (
    <dialog ref={ref} className="modal" aria-labelledby={id}
      onCancel={(e) => { e.preventDefault(); onClose() }}
      onClick={(e) => { if (e.target === ref.current) onClose() }}>
      <header className="flex shrink-0 items-center justify-between border-b border-line py-1 pr-1.5 pl-5">
        <h2 id={id} className="text-[17px] font-bold">{title}</h2>
        <button type="button" className="icon-btn" aria-label={t('close')} onClick={onClose}><Icon name="close" /></button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-4" tabIndex={-1}>{children}</div>
      {footer && (
        <footer className="flex shrink-0 gap-3 border-t border-line px-5 pt-3 pb-[max(12px,env(safe-area-inset-bottom))]">{footer}</footer>
      )}
    </dialog>
  )
}
