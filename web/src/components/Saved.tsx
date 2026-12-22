import { useRef, useState, type ChangeEvent } from 'react'
import type { Result } from '../lib/filters'
import { exportSaved, ImportError, MAX_IMPORT_BYTES, type ImportProblem, type SavedPlace } from '../lib/saved'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import type { T } from '../i18n'
import { BranchList } from './BranchList'
import { Message } from './Discover'
import { Icon } from './Icon'
import { NewList } from './NewList'

function problemText(p: ImportProblem, t: T): string {
  switch (p.code) {
    case 'json': return t('importErrorJson')
    case 'format': return t('importErrorFormat')
    case 'version': return t('importErrorVersion')
    case 'size': return t('importErrorSize')
    case 'entry': return t('importErrorEntry', { n: p.index })
  }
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
  const file = useRef<HTMLInputElement>(null)

  const all = Object.values(places).sort((a, b) => b.savedAt.localeCompare(a.savedAt))
  const matches = (p: SavedPlace) =>
    show === 'all' || (typeof show === 'object' ? p.lists.includes(show.list) : p.visited === (show === 'visited'))
  const shown = all.filter(matches)
  const results = shown.flatMap((p): Result[] => {
    const branch = ix?.branches.get(p.branchId)
    return branch ? [{ branch, distance: null }] : []
  })
  const missing = ix ? shown.filter((p) => !ix.branches.has(p.branchId)) : []
  const current = typeof show === 'object' ? lists.find((l) => l.id === show.list) : undefined

  const download = () => {
    const url = URL.createObjectURL(new Blob([exportSaved({ places: all, lists })], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `umamap-saved-${new Date().toISOString().slice(0, 10)}.json`
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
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
    return <button key={label} type="button" role="radio" aria-checked={on} className="chip" onClick={() => { setShow(value); setDeleting(null) }}><span>{label}</span></button>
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
            <NewList onCreated={(list) => setShow({ list })} />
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
              {missing.map((p) => (
                <li key={p.branchId} className="flex items-center border-t border-line py-2">
                  <span className="flex-1"><b lang="ja">{p.name}</b><span className="block text-[13px] text-ink2">{t('missingPlace')}</span>
                    {p.note && <span className="block text-[13px] whitespace-pre-line">{p.note}</span>}</span>
                  <button type="button" className="icon-btn text-accent" aria-label={t('unsavePlace', { name: p.name })}
                    onClick={() => {
                      const gone = useSaved.getState().remove(p.branchId)
                      if (gone) notify('removedToast', { name: p.name }, () => useSaved.getState().restore(gone))
                    }}><Icon name="bookmark" fill /></button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <div className="border-t border-line px-4 py-4 desk:px-5">
        <div className="flex gap-2">
          <button type="button" className="btn flex-1" disabled={all.length === 0} onClick={download}>{t('exportSaved')}</button>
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
