import { DATA_URL } from '../config'
import { validateDataset } from './validate'

/** `fresh` skips every cache: the query string keeps the service worker out of the way. */
export async function loadDataset(fresh = false) {
  const res = await (fresh
    ? fetch(`${DATA_URL}?fresh=1`, { cache: 'no-cache', signal: AbortSignal.timeout(15_000) })
    : fetch(DATA_URL))
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  // `import.meta.env.MODE` is a build-time constant, so production refuses fixtures.
  return validateDataset(await res.json(), { allowFixtures: import.meta.env.MODE === 'e2e' })
}
