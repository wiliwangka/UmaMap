import { useRef, useState, type ChangeEvent } from 'react'
import { downloadSaved } from '../lib/download'
import type { Result } from '../lib/filters'
import { ImportError, MAX_IMPORT_BYTES, type ImportProblem, type SavedPlace } from '../lib/saved'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import { joinList, type T } from '../i18n'
import { BranchList } from './BranchList'
import { Message } from './Discover'
import { Icon } from './Icon'
import { NewList } from './NewList'
import { SavedFields } from './SavedFields'

function problemText(p: ImportProblem, t: T): string {
  switch (p.code) {
    case 'json': return t('importErrorJson')
    case 'format': return t('importErrorFormat')
    case 'version': return t('importErrorVersion')
    case 'size': return t('importErrorSize')
    case 'entry': return t('importErrorEntry', { n: p.index })
  }
}

/** A saved place that has left the data. It has no page of its own any more, so its note and lists are kept and edited here. */
function MissingRow({ place: p, editing, onEdit }: { place: SavedPlace; editing: boolean; onEdit: (on: boolean) => void }) {
  const { t, lang } = useT()
  const lists = useSaved((s) => s.lists)
  const marks = [...(p.visited ? [t('visited')] : []), ...lists.filter((l) => p.lists.includes(l.id)).map((l) => l.name)]
  const remove = () => {
    const gone = useSaved.getState().remove(p.branchId)
    if (gone) useApp.getState().notify('removedToast', { name: p.name }, () => useSaved.getState().restore(gone))
  }
  return (
    <li data-missing={p.branchId} className="border-t border-line py-2">
      <div className="flex items-start">
        <div className="min-w-0 flex-1 break-words">
          <p lang="ja" className="font-bold">{p.name}</p>
          <p className="text-[13px] text-ink2">{t('missingPlace')}</p>
          {marks.length > 0 && <p className="text-[13px] font-semibold">{joinList(marks, lang)}</p>}
          {p.note && !editing && <p className="mt-1.5 border-l-2 border-accent pl-2 text-[13px] whitespace-pre-line">{p.note}</p>}
        </div>
        <button type="button" className="icon-btn -mr-2.5 text-accent" aria-label={t('unsavePlace', { name: p.name })} onClick={remove}><Icon name="bookmark" fill /></button>
      </div>
      <button type="button" className="link inline-flex min-h-11 items-center gap-1 text-[13px]" aria-expanded={editing} onClick={() => onEdit(!editing)}>
        {t('editSaved')}<span lang="ja" className="sr-only">{p.name}</span><Icon name={editing ? 'up' : 'down'} size={14} />
      </button>
      {editing && <div className="pb-2"><SavedFields place={p} /></div>}
    </li>
  )
}

type Show = 'all' | 'visited' | 'unvisited' | { list: string }

export function Saved() {
  const { t } = useT()
  const ix = useApp((s) => s.ix)
  const savedOnMap = useApp((s) => s.savedOnMap)
  const { set, notify } = useApp.getState()
  const { places, lists, persistent } = useSaved()
  const [show, setShow] = useState<Show>('all')
  const [error, setError] = useState<string | null>(null)
  const [shortened, setShortened] = useState(0)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const file = useRef<HTMLInputElement>(null)

  const all = Object.values(places).sort((a, b) => b.savedAt.localeCompare(a.savedAt))
  // The one that is being edited stays, even if the edit takes it out of the shown list.
  const matches = (p: SavedPlace) => p.branchId === editing ||
    show === 'all' || (typeof show === 'object' ? p.lists.includes(show.list) : p.visited === (show === 'visited'))
  const shown = all.filter(matches)
  const results = shown.flatMap((p): Result[] => {
    const branch = ix?.branches.get(p.branchId)
    return branch ? [{ branch, distance: null }] : []
  })
  const missing = ix ? shown.filter((p) => !ix.branches.has(p.branchId)) : []
  const current = typeof show === 'object' ? lists.find((l) => l.id === show.list) : undefined

  const upload = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    setError(null)
    setShortened(0)
    try {
      if (f.size > MAX_IMPORT_BYTES) throw new ImportError({ code: 'size' })
      const done = await useSaved.getState().importText(await f.text())
      notify('importDone', { n: done.count })
      setShortened(done.shortened)
    } catch (err) {
      setError(err instanceof ImportError ? problemText(err.problem, t) : t('importErrorJson'))
    }
  }
  const tab = (label: string, value: Show) => {
    const on = typeof value === 'object' ? typeof show === 'object' && show.list === value.list : show === value
    return <button key={label} type="button" role="radio" aria-checked={on} className="chip" onClick={() => { setShow(value); setDeleting(null); setEditing(null) }}><span>{label}</span></button>
  }

  return (
    <div>
      {!persistent && <p role="alert" className="mx-4 my-2 border-l-2 border-accent pl-2.5 text-[14px] desk:mx-5">{t('storageFailed')}</p>}
      {all.length === 0 && lists.length === 0 ? <Message title={t('savedEmpty')} hint={t('savedEmptyHint')} /> : (
        <>
          <div className="flex flex-wrap items-center gap-x-1.5 px-4 pt-1 desk:px-5">
            <div role="radiogroup" aria-label={t('lists')} className="contents">
              {tab(t('savedAll'), 'all')}{tab(t('filterUnvisited'), 'unvisited')}{tab(t('filterVisited'), 'visited')}
              {lists.map((l) => tab(l.name, { list: l.id }))}
            </div>
            <NewList onCreated={(list) => { setEditing(null); setShow({ list }) }} />
          </div>
          {current && (
            <div className="px-4 desk:px-5">
              {deleting === current.id ? (
                <div role="alert" className="py-1 text-[14px]">
                  <p>{t('deleteListConfirm', { name: current.name })}</p>
                  <div className="mt-2 flex gap-2">
                    <button type="button" className="btn" onClick={() => setDeleting(null)}>{t('cancel')}</button>
                    <button type="button" className="btn btn-main" onClick={() => { useSaved.getState().deleteList(current.id); setShow('all'); setDeleting(null) }}>{t('delete')}</button>
                  </div>
                </div>
              ) : (
                <button type="button" className="inline-flex min-h-11 items-center gap-1.5 text-[13px] text-ink2" onClick={() => setDeleting(current.id)}>
                  <Icon name="trash" size={16} />{t('deleteList', { name: current.name })}
                </button>
              )}
            </div>
          )}
          <label className="flex min-h-11 items-center justify-between px-4 text-[14px] desk:px-5">
            <span className="tnum font-semibold">{t('countPlaces', { n: shown.length })}</span>
            <span className="flex items-center gap-2">{t('showSavedOnMap')}
              <input type="checkbox" className="size-5 accent-(--c-accent)" checked={savedOnMap} onChange={(e) => set({ savedOnMap: e.target.checked })} />
            </span>
          </label>
          <BranchList results={results} states={null} notes={places} />
          {missing.length > 0 && (
            <ul className="px-4 pb-3 desk:px-5">
              {missing.map((p) => <MissingRow key={p.branchId} place={p} editing={editing === p.branchId} onEdit={(on) => setEditing(on ? p.branchId : null)} />)}
            </ul>
          )}
        </>
      )}
      <div className="border-t border-line px-4 py-4 desk:px-5">
        <div className="flex gap-2">
          <button type="button" className="btn flex-1" disabled={all.length === 0} onClick={downloadSaved}>{t('exportSaved')}</button>
          <button type="button" className="btn flex-1" onClick={() => file.current?.click()}>{t('importSaved')}</button>
          <input ref={file} type="file" accept="application/json,.json" className="hidden" aria-label={t('importSaved')} onChange={(e) => void upload(e)} />
        </div>
        {shortened > 0 && <p role="alert" className="mt-2 text-[14px]">{t('importShortened', { n: shortened })}</p>}
        {error && <p role="alert" className="mt-2 text-[14px] text-accent">{error}</p>}
        <p className="mt-2 text-[13px] text-ink2">{t('savedOnDevice')}</p>
      </div>
    </div>
  )
}
