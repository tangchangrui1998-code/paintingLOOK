import { computed, ref, shallowRef } from 'vue'
import { domain, experimentDomains, inScope } from '../domains'
import { readBook, saveBook } from '../notebooks'
import { phases, type Experiment, type Evidence, type Opportunity, type Reference } from './checkLinks'
export { phases, type Experiment, type Evidence, type Opportunity } from './checkLinks'

export type Source = {
  title: string
  evidence: readonly Evidence[]
  note?: string
  domain?: string
  idea?: string
  origin?: string
}

const newId = () => crypto.randomUUID?.() || crypto.getRandomValues(new Uint32Array(4)).join('-')
const list = shallowRef(readBook<Experiment[]>('experiments', []))
const links = shallowRef(readBook<Record<string, Opportunity>>('opportunities', {}))
// Old browser migrations can reach the in-memory editor before the first
// database read. Never make a bare numeric ID a clickable local review.
for (const row of [...list.value, ...Object.values(links.value)]) {
  for (const e of row.evidence || []) {
    if (e.observation && !(e.identity && e.fingerprint && e.revision)) {
      e.archivedObservation = e.observation
      delete e.observation
    }
  }
}
// A standalone experiment export may be restored without its full opportunity notebook.
// Display the archived name and link only. Experiment evidence need not apply to every card.
for (const row of list.value) {
  for (const ref of row.opportunities || []) {
    if (!Object.hasOwn(links.value, ref.id)) links.value[ref.id] = {...ref, domain:row.domain, evidence:[]}
  }
}
export const experiments = computed(() => list.value)
export const scopeExperiments = computed(() => list.value.filter(row => inScope(row.domain)))
export const opportunities = computed(() => Object.values(links.value))
export const byName = computed(() => new Map(opportunities.value.map(o => [o.name, o])))
export const jumpTo = ref('')
export const ideaTarget = ref('')
export const reviewTarget = ref<Evidence>()

export function viewExperiment(row: Experiment) {
  if (!inScope(row.domain)) domain.value = 'all'
  jumpTo.value = row.id
  location.hash = 'experiments'
}
export function viewIdea(item: Reference) {
  const linked = links.value[item.id]
  if (!linked || !inScope(linked.domain)) domain.value = 'all'
  ideaTarget.value = item.name
  location.hash = 'ideas'
}
export function viewReview(e: Evidence) {
  if (!e.observation || !e.identity || !e.fingerprint || !e.revision) return
  reviewTarget.value = e
  location.hash = 'review'
}

export function sameEvidence(a: Evidence, b: Evidence) {
  return !!(a.observation && a.identity && a.fingerprint && a.revision &&
    a.observation === b.observation && a.identity === b.identity &&
    a.fingerprint === b.fingerprint && a.revision === b.revision && a.url === b.url && a.title === b.title)
}

// An observation is distinct even if another observation quotes the very same URL.
export function mergeEvidence(...sets: (readonly Evidence[])[]): Evidence[] {
  const results = new Map<string,Evidence>()
  for (const row of sets.flat()) {
    const key = row.observation || row.archivedObservation
      ? JSON.stringify([row.identity, row.fingerprint, row.observation, row.archivedObservation, row.revision, row.url, row.title])
      : row.url
    if (key && !results.has(key)) results.set(key, row)
  }
  return [...results.values()]
}
export function sources(row: Experiment) {
  return row.evidence?.length ? row.evidence : row.url ? [{url:row.url, title:row.name}] : []
}

function inferDomain(source: Source) {
  const url = source.evidence[0]?.url || ''
  return source.domain || (domain.value !== 'all' ? domain.value :
    experimentDomains.value[url] || experimentDomains.value[url.replace(/\/issues\/\d+\/?$/, '')])
}

// The first explicit association gives a published or personal idea its own persistent ID.
// Keep evidence snapshots so later changes in editorial ordering cannot sever provenance.
export function rememberIdea(name: string, source: Source, custom = false) {
  const prior = byName.value.get(name)
  const item: Opportunity = {
    id: newId(), name, domain: inferDomain(source), custom, ...prior,
    evidence: mergeEvidence(prior?.evidence || [], source.evidence),
  }
  if (!saveBook('opportunities', {...links.value, [item.id]:item})) return
  links.value = {...links.value, [item.id]:item}
  return item
}

function origin(source: Source) {
  return source.origin || JSON.stringify([source.title, source.evidence[0]?.url])
}
export function matches(row: Experiment, source: Source) {
  const first = source.evidence[0]
  const idea = source.idea && byName.value.get(source.idea)
  if (idea && row.opportunities?.some(o => o.id === idea.id)) return true
  // A single reviewed observation may already be in a different experiment.
  // Mark the group as saved only when every displayed revision is attached.
  if (source.origin?.startsWith('overview/')) {
    return source.evidence.length > 0 && source.evidence.every(ref => row.evidence?.some(e => sameEvidence(e, ref)))
  }
  if (first?.observation && !source.idea) return !!row.evidence?.some(e => sameEvidence(e,first))
  // Old browser exports have no origin or IDs for their sources. Never match by URL alone.
  return row.origin ? row.origin === origin(source) :
    row.name === source.title && source.evidence.some(e => e.url && e.url === row.url)
}

export function canAttach(row: Experiment, source: Source) {
  // An old title/URL match is useful for navigation, but does not prove that the
  // user has linked an observation, a particular revision or a specific idea.
  const id = source.idea && byName.value.get(source.idea)?.id
  if (source.idea && !row.opportunities?.some(o => o.id === id)) return true
  const prior = sources(row)
  return mergeEvidence(prior, source.evidence).length > prior.length
}

function persist(rows: Experiment[]) {
  if (!saveBook('experiments', rows)) return false
  list.value = rows
  return true
}

export function addExperiment(source: Source, title: string, existing?: Experiment) {
  const idea = source.idea ? rememberIdea(source.idea, source) : undefined
  if (source.idea && !idea) return false
  const refs = [...existing?.opportunities || []]
  if (idea && !refs.some(item => item.id === idea.id)) refs.push({id:idea.id, name:idea.name})
  const evidence = mergeEvidence(existing ? sources(existing) : [], source.evidence)
  const row: Experiment = {
    id:newId(), name:title, trial:source.note || '', domain:inferDomain(source),
    ...(!existing && {origin:origin(source)}), phase:phases[0], url:evidence[0]?.url || '',
    ...existing, evidence, opportunities:refs,
  }
  if (!persist([row, ...list.value.filter(x => x.id !== row.id)])) return false
  viewExperiment(row)
  return true
}

export function editExperiment(id: string, change: Partial<Omit<Experiment, 'id'|'url'>>) {
  if (!list.value.some(row => row.id === id)) return false
  return persist(list.value.map(row => row.id === id ? {...row, ...change} : row))
}

export function exportExperiments(day: string) {
  const blob = new Blob([JSON.stringify(scopeExperiments.value, null, 2)], { type: 'application/json' })
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(blob)
  anchor.download = 'experiments-' + day + '.json'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
}
