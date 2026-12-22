import 'fake-indexeddb/auto'
import { IDBFactory } from 'fake-indexeddb'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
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
  it('leaves a long local note whole when the file adds nothing to it', () => {
    const place = data.places[0]
    if (!place) throw new Error('fixture')
    const note = 'x'.repeat(MAX_NOTE + 500)
    for (const theirs of ['', 'xxx']) {
      const { merged, shortened } = mergeSaved({ lists: [], places: [{ ...place, note }] }, { lists: [], places: [{ ...place, note: theirs }] })
      expect(shortened).toBe(0)
      expect(merged.places[0]?.note).toBe(note)
    }
    const { merged, shortened } = mergeSaved({ lists: [], places: [{ ...place, note }] }, data)
    expect(shortened).toBe(1)
    expect(merged.places[0]?.note.startsWith(note)).toBe(true)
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

// Tabs from one test must not hear, or recover into, the next one.
const channels: BroadcastChannel[] = []
const RealChannel = BroadcastChannel
class TestChannel extends RealChannel {
  constructor(name: string) {
    super(name)
    channels.push(this)
  }
}
afterEach(() => channels.splice(0).forEach((c) => c.close()))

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
    vi.stubGlobal('BroadcastChannel', TestChannel)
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

describe('losing the storage connection', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    vi.stubGlobal('indexedDB', new IDBFactory())
    vi.stubGlobal('BroadcastChannel', undefined)
  })
  const lost = () => {
    throw new DOMException('Connection to Indexed Database server lost', 'UnknownError')
  }
  /** Every use of storage fails until the returned function is called. */
  const outage = () => {
    const spies = [vi.spyOn(IDBDatabase.prototype, 'transaction').mockImplementation(lost), vi.spyOn(indexedDB, 'open').mockImplementation(lost)]
    return () => spies.forEach((s) => s.mockRestore())
  }

  it('reopens and retries a write that hit a dropped connection', async () => {
    const a = await tab()
    vi.spyOn(IDBDatabase.prototype, 'transaction').mockImplementationOnce(lost)
    a.getState().save('fixture-a', '試験')
    await a.getState().settled()
    expect(a.getState().persistent).toBe(true)
    expect((await tab()).getState().places['fixture-a']).toBeDefined()
  })

  it('stores everything kept in memory once a later write works', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().save('fixture-gone', '試験')
    await a.getState().settled()
    const repair = outage()
    a.getState().update('fixture-a', { note: 'during' })
    a.getState().remove('fixture-gone')
    const list = a.getState().addList('Day one')
    a.getState().setInList('fixture-a', list?.id ?? '', true)
    await a.getState().importText(exportSaved({ lists: [], places: [{ branchId: 'fixture-i', name: '試験', savedAt: at, lists: [], visited: true, note: '' }] }))
    expect(a.getState().persistent).toBe(false)
    repair()
    a.getState().save('fixture-b', '試験')
    await a.getState().settled()
    expect(a.getState().persistent).toBe(true)
    const { places, lists } = (await tab()).getState()
    expect(Object.keys(places).sort()).toEqual(['fixture-a', 'fixture-b', 'fixture-i'])
    expect(places['fixture-a']).toMatchObject({ note: 'during', lists: [list?.id] })
    expect(lists.map((l) => l.name)).toEqual(['Day one'])
  })

  it('tries again when the page becomes visible', async () => {
    const page = Object.assign(new EventTarget(), { visibilityState: 'visible' })
    vi.stubGlobal('document', page)
    const a = await tab()
    const repair = outage()
    a.getState().save('fixture-a', '試験')
    await a.getState().settled()
    expect(a.getState().persistent).toBe(false)
    repair()
    page.dispatchEvent(new Event('visibilitychange'))
    await a.getState().settled()
    expect(a.getState().persistent).toBe(true)
    expect((await tab()).getState().places['fixture-a']).toBeDefined()
  })

  it('does not undo what another tab stored during the outage', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().save('fixture-b', '試験')
    await a.getState().settled()
    const repair = outage()
    a.getState().update('fixture-a', { visited: true })
    a.getState().update('fixture-b', { note: 'mine' })
    await a.getState().settled()
    repair()
    const b = await tab()
    b.getState().update('fixture-a', { note: 'newer' })
    b.getState().update('fixture-b', { note: 'theirs' })
    b.getState().save('fixture-c', '試験')
    await b.getState().settled()
    await a.getState().init()
    await a.getState().settled()
    expect(a.getState().places['fixture-a']).toMatchObject({ visited: true, note: 'newer' })
    expect(a.getState().places['fixture-b']?.note).toBe('mine')
    expect(a.getState().places['fixture-c']).toBeDefined()
  })

  /** Only writes of this one place fail, as when a single write in a queue is hit. */
  const refuse = (branchId: string) => {
    const real = IDBObjectStore.prototype.put
    const spy = vi.spyOn(IDBObjectStore.prototype, 'put').mockImplementation(function (this: IDBObjectStore, value: unknown, key?: IDBValidKey) {
      if ((value as { branchId?: string }).branchId === branchId) lost()
      return key === undefined ? real.call(this, value) : real.call(this, value, key)
    })
    return () => spy.mockRestore()
  }
  const file = (branchId: string, note = '') =>
    exportSaved({ lists: [], places: [{ branchId, name: '試験', savedAt: at, lists: [], visited: true, note }] })
  const ids = async () => Object.keys((await tab()).getState().places).sort()

  it('keeps every earlier place when a save made before loading fails', async () => {
    const a = await tab()
    for (const id of ['fixture-1', 'fixture-2', 'fixture-3']) a.getState().save(id, '試験')
    a.getState().update('fixture-1', { note: 'earlier' })
    await a.getState().settled()
    const repair = refuse('fixture-new')
    const b = await tab(false)
    const loading = b.getState().init()
    b.getState().save('fixture-new', '試験')
    await loading
    await b.getState().settled()
    expect(b.getState().persistent).toBe(false)
    expect(Object.keys(b.getState().places).sort()).toEqual(['fixture-1', 'fixture-2', 'fixture-3', 'fixture-new'])
    repair()
    await b.getState().init()
    expect(b.getState().persistent).toBe(true)
    expect(await ids()).toEqual(['fixture-1', 'fixture-2', 'fixture-3', 'fixture-new'])
    expect(b.getState().places['fixture-1']?.note).toBe('earlier')
  })

  it('keeps what another tab stored while writes were queued here', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    await a.getState().settled()
    const b = await tab()
    b.getState().save('fixture-b', '試験')
    b.getState().update('fixture-a', { note: 'from B' })
    await b.getState().settled()
    const repair = refuse('fixture-y')
    a.getState().save('fixture-x', '試験')
    a.getState().save('fixture-y', '試験')
    await a.getState().settled()
    repair()
    await a.getState().init()
    expect(await ids()).toEqual(['fixture-a', 'fixture-b', 'fixture-x', 'fixture-y'])
    expect(a.getState().places['fixture-a']?.note).toBe('from B')
  })

  it('keeps an import that worked when the write after it failed', async () => {
    const a = await tab()
    const repair = refuse('fixture-y')
    const importing = a.getState().importText(file('fixture-i'))
    a.getState().save('fixture-y', '試験')
    expect(await importing).toEqual({ count: 1, shortened: 0 })
    await a.getState().settled()
    expect(Object.keys(a.getState().places).sort()).toEqual(['fixture-i', 'fixture-y'])
    repair()
    await a.getState().init()
    expect(await ids()).toEqual(['fixture-i', 'fixture-y'])
  })

  it('keeps everything when an import fails right after an outage', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    await a.getState().settled()
    const over = outage()
    a.getState().update('fixture-a', { note: 'during' })
    await a.getState().settled()
    over()
    const b = await tab()
    b.getState().save('fixture-b', '試験')
    await b.getState().settled()
    const repair = refuse('fixture-i')
    expect(await a.getState().importText(file('fixture-i', 'imported'))).toEqual({ count: 1, shortened: 0 })
    expect(a.getState().persistent).toBe(false)
    expect(a.getState().places['fixture-i']?.note).toBe('imported')
    a.getState().update('fixture-i', { note: 'edited after' })
    await a.getState().settled()
    repair()
    await a.getState().init()
    expect(await ids()).toEqual(['fixture-a', 'fixture-b', 'fixture-i'])
    expect(a.getState().places['fixture-i']?.note).toBe('edited after')
    expect(a.getState().places['fixture-a']?.note).toBe('during')
  })

  it('applies a delete made during the outage and nothing else', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().save('fixture-b', '試験')
    await a.getState().settled()
    const repair = outage()
    a.getState().update('fixture-a', { note: 'then removed' })
    a.getState().remove('fixture-a')
    await a.getState().settled()
    repair()
    const b = await tab()
    b.getState().update('fixture-a', { visited: true })
    await b.getState().settled()
    await a.getState().init()
    expect(a.getState().places['fixture-a']).toBeUndefined()
    expect(await ids()).toEqual(['fixture-b'])
  })

  it('can repeat an operation that was stored but reported as failed', async () => {
    const a = await tab()
    a.getState().save('fixture-a', '試験')
    a.getState().update('fixture-a', { note: 'mine' })
    await a.getState().settled()
    const real = IDBDatabase.prototype.transaction
    let lied = 0
    /** Commits for real, then tells the caller that it failed. */
    const lieOnce = () => vi.spyOn(IDBDatabase.prototype, 'transaction').mockImplementationOnce(function (this: IDBDatabase, ...args) {
      const tx = real.apply(this, args)
      const listen = tx.addEventListener.bind(tx) as (type: string, fn: EventListener) => void
      tx.addEventListener = ((type: string, fn: EventListener) => {
        if (type === 'complete') return
        if (type === 'error') listen('complete', (e) => { lied++; fn(e) })
        else listen(type, fn)
      }) as typeof tx.addEventListener
      return tx
    })
    lieOnce()
    expect(await a.getState().importText(file('fixture-a', 'imported'))).toMatchObject({ count: 1 })
    expect(lied).toBeGreaterThan(0)
    expect((await tab()).getState().places['fixture-a']?.note).toBe('mine\nimported')

    // Undo must bring back what was really stored, even if the delete ran twice.
    const b = await tab()
    b.getState().update('fixture-a', { note: 'newest' })
    await b.getState().settled()
    lieOnce()
    const gone = a.getState().remove('fixture-a')
    if (gone) a.getState().restore(gone)
    await a.getState().settled()
    expect(a.getState().places['fixture-a']?.note).toBe('newest')
  })
})
