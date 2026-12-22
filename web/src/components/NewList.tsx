import { useState } from 'react'
import { MAX_LIST_NAME } from '../lib/saved'
import { useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import { Icon } from './Icon'

export function NewList({ onCreated }: { onCreated: (id: string) => void }) {
  const { t } = useT()
  const [name, setName] = useState<string | null>(null)
  const [clash, setClash] = useState(false)
  if (name === null) {
    return <button type="button" className="chip" onClick={() => setName('')}><span className="border-dashed!"><Icon name="plus" size={16} />{t('newList')}</span></button>
  }
  return (
    <form className="w-full py-1" onSubmit={(e) => {
      e.preventDefault()
      if (!name.trim()) return
      const list = useSaved.getState().addList(name)
      if (!list) {
        setClash(true)
        return
      }
      onCreated(list.id)
      setName(null)
      setClash(false)
    }}>
      <div className="flex gap-2">
        <input autoFocus className="field flex-1" aria-label={t('listName')} placeholder={t('listName')} maxLength={MAX_LIST_NAME} value={name}
          aria-invalid={clash} onChange={(e) => { setName(e.target.value); setClash(false) }} />
        <button type="submit" className="btn btn-main" disabled={!name.trim()}>{t('createList')}</button>
        <button type="button" className="icon-btn" aria-label={t('cancel')} onClick={() => { setName(null); setClash(false) }}><Icon name="close" size={18} /></button>
      </div>
      {clash && <p role="alert" className="mt-1 text-[13px] text-accent">{t('listExists')}</p>}
    </form>
  )
}
