import 'fake-indexeddb/auto'
import { IDBFactory } from 'fake-indexeddb'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { exportSaved, ImportError, MAX_NOTE, mergeSaved, parseImport, type SavedData } from '../../src/lib/saved'

const at = '2026-12-01T00:00:00.000Z'
const data: SavedData = {
  lists: [{ id: 'l1', name: 'Day one', createdAt: at }],
  places: [{ branchId: 'fixture-a', name: '試験', savedAt: at, lists: ['l1'], visited: true, note: 'window seat' }],
}
const problem = (text: string) => {
  try {
    parseImport(text)
  } catch (e) {
    return e instanceof ImportError ? e.problem : e
  }
  return null
}

describe('saved places file', () => {
  it('round-trips', () => expect(parseImport(exportSaved(data))).toEqual(data))
  it('explains what is wrong', () => {
    expect(problem('{')).toEqual({ code: 'json' })
    expect(problem('[]')).toEqual({ code: 'format' })
    expect(problem('{"app":"other","places":[],"lists":[]}')).toEqual({ code: 'format' })
    expect(problem('{"app":"umamap","version":9,"places":[],"lists":[]}')).toEqual({ code: 'version' })
    expect(problem(exportSaved({ lists: [], places: [data.places[0], { branchId: 'x' }] as never }))).toEqual({ code: 'entry', index: 2 })
    expect(problem(' '.repeat(2 * 1024 * 1024 + 1))).toEqual({ code: 'size' })
  })
  it('drops links to lists that are not in the file', () => {
    expect(parseImport(exportSaved({ ...data, lists: [] })).places[0]?.lists).toEqual([])
  })
  it('merges without losing local notes', () => {
    const mine: SavedData = {
      lists: [{ id: 'other-id', name: 'Day one', createdAt: at }],
      places: [{ branchId: 'fixture-a', name: '試験', savedAt: at, lists: [], visited: false, note: 'mine' }],
    }
    const { merged, shortened } = mergeSaved(mine, data)
    expect(shortened).toBe(0)
    expect(merged.lists).toHaveLength(1)
    expect(merged.places).toEqual([{ ...mine.places[0], visited: true, lists: ['other-id'], note: 'mine\nwindow seat' }])
  })
  it('counts merged notes that had to be shortened', () => {
    const place = data.places[0]
    if (!place) throw new Error('fixture')
    const mine = { lists: [], places: [{ ...place, lists: [], note: 'x'.repeat(MAX_NOTE - 3) }] }
    const { merged, shortened } = mergeSaved(mine, data)
    expect(shortened).toBe(1)
    expect(merged.places[0]?.note).toHaveLength(MAX_NOTE)
  })
})

/** A fresh module copy has its own state and connection, like another browser tab. */
async function tab(start = true) {
  vi.resetModules()
  const store = (await import('../../src/store/saved')).useSaved
  if (start) await store.getState().init()
  return store
}

describe('saved store', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    vi.stubGlobal('indexedDB', new IDBFactory())
  })

  it('persists across reloads', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().update('fixture-a', { note: 'hello' })
    await a.getState().settled()
    expect((await tab()).getState().places['fixture-a']?.note).toBe('hello')
  })

  it('keeps working in memory when storage fails', async () => {
    vi.spyOn(indexedDB, 'open').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    const s = await tab()
    s.getState().save('fixture-b', '試験')
    s.getState().update('fixture-b', { note: 'kept' })
    await s.getState().settled()
    expect(s.getState().persistent).toBe(false)
    expect(s.getState().places['fixture-b']?.note).toBe('kept')
    expect(await s.getState().importText(exportSaved(data))).toEqual({ count: 1, shortened: 0 })
    expect(s.getState().places['fixture-a']).toBeDefined()
  })

  describe('with two tabs that cannot hear each other', () => {
    beforeEach(() => vi.stubGlobal('BroadcastChannel', undefined))

    it('changes only the field that was edited', async () => {
      const a = await tab()
      a.getState().save('fixture-a', '試験')
      const list = a.getState().addList('Day one')
      await a.getState().settled()
      const b = await tab()
      a.getState().update('fixture-a', { note: 'from A' })
      a.getState().setInList('fixture-a', list?.id ?? '', true)
      await a.getState().settled()
      b.getState().update('fixture-a', { visited: true })
      const other = b.getState().addList('Day two')
      b.getState().setInList('fixture-a', other?.id ?? '', true)
      b.getState().save('fixture-a', '試験')
      await b.getState().settled()
      const place = (await tab()).getState().places['fixture-a']
      expect(place).toMatchObject({ note: 'from A', visited: true })
      expect(place?.lists.sort()).toEqual([list?.id, other?.id].sort())
    })

    it('undo brings back the stored note, not a stale one', async () => {
      const a = await tab()
      a.getState().save('fixture-a', '試験')
      await a.getState().settled()
      const b = await tab()
      a.getState().update('fixture-a', { note: 'from A' })
      await a.getState().settled()
      const gone = b.getState().remove('fixture-a')
      if (gone) b.getState().restore(gone)
      await b.getState().settled()
      expect(b.getState().places['fixture-a']?.note).toBe('from A')
    })

    it('imports on top of what is stored and leaves other places alone', async () => {
      const a = await tab()
      a.getState().save('fixture-a', '試験')
      a.getState().save('fixture-z', '試験')
      await a.getState().settled()
      const b = await tab()
      a.getState().update('fixture-a', { note: 'from A' })
      a.getState().update('fixture-z', { note: 'untouched' })
      await a.getState().settled()
      expect(await b.getState().importText(exportSaved(data))).toEqual({ count: 1, shortened: 0 })
      const { places, lists } = (await tab()).getState()
      expect(places['fixture-a']?.note).toBe('from A\nwindow seat')
      expect(places['fixture-z']?.note).toBe('untouched')
      expect(lists.map((l) => l.name)).toEqual(['Day one'])
    })

    it('deleting a list keeps notes written elsewhere', async () => {
      const a = await tab()
      await a.getState().importText(exportSaved(data))
      const b = await tab()
      a.getState().update('fixture-a', { note: 'newer' })
      await a.getState().settled()
      b.getState().deleteList('l1')
      await b.getState().settled()
      expect((await tab()).getState().places['fixture-a']).toMatchObject({ note: 'newer', lists: [] })
    })
  })

  it('keeps changes made before loading finished', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().update('fixture-a', { note: 'old note' })
    a.getState().addList('Day one')
    await a.getState().settled()
    const b = await tab(false)
    const loading = b.getState().init()
    b.getState().save('fixture-a', '試験')
    b.getState().addList('Day two')
    await loading
    expect(b.getState().lists.map((l) => l.name)).toContain('Day two')
    await b.getState().settled()
    expect(b.getState().places['fixture-a']?.note).toBe('old note')
    expect((await tab()).getState().lists.map((l) => l.name).sort()).toEqual(['Day one', 'Day two'])
  })

  it('shows changes from another tab', async () => {
    const a = await tab()
    const b = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().update('fixture-a', { note: 'hello' })
    await vi.waitFor(() => expect(b.getState().places['fixture-a']?.note).toBe('hello'))
    b.getState().remove('fixture-a')
    await vi.waitFor(() => expect(a.getState().places['fixture-a']).toBeUndefined())
  })
})
