import { useId } from 'react'
import { MAX_NOTE, type SavedPlace } from '../lib/saved'
import { useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import { NewList } from './NewList'
import { Icon } from './Icon'

export function SavedFields({ place }: { place: SavedPlace }) {
  const { t } = useT()
  const id = useId()
  const lists = useSaved((s) => s.lists)
  const { update, setInList } = useSaved.getState()
  const persistent = useSaved((s) => s.persistent)
  const toggleList = (list: string) => setInList(place.branchId, list, !place.lists.includes(list))
  return (
    <div className="space-y-3">
      <button type="button" className="chip" aria-pressed={place.visited} onClick={() => update(place.branchId, { visited: !place.visited })}>
        <span>{place.visited && <Icon name="check" size={16} />}{t(place.visited ? 'visited' : 'markVisited')}</span>
      </button>
      <div>
        <p className="text-[13px] text-ink2">{t('addToLists')}</p>
        <div className="flex flex-wrap items-center gap-x-1.5" role="group" aria-label={t('addToLists')}>
          {lists.map((l) => (
            <button key={l.id} type="button" className="chip" aria-pressed={place.lists.includes(l.id)} onClick={() => toggleList(l.id)}><span>{l.name}</span></button>
          ))}
          <NewList onCreated={toggleList} />
        </div>
      </div>
      <div>
        <label htmlFor={id} className="text-[13px] text-ink2">{t('notes')}</label>
        <textarea id={id} className="field mt-1 min-h-24" rows={3} maxLength={MAX_NOTE} placeholder={t('notesPlaceholder')}
          value={place.note} onChange={(e) => update(place.branchId, { note: e.target.value })} />
        <p className={persistent ? 'text-[12px] text-ink2' : 'text-[13px] text-accent'}>{t(persistent ? 'notesSaved' : 'storageFailed')}</p>
      </div>
    </div>
  )
}
