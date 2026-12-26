// Schema v1. Names, source order and fault placement are part of the fixture.
const suffixes = new Map([
  [4, '_镜头'],
  [8, ' second pass'],
  [12, ',v2'],
  [16, '_' + 'long-name-'.repeat(19)]
])
const faults = ['empty', 'text', 'truncated']

function integer(value, min, max, field) {
  if (!Number.isInteger(value) || value < min || value > max) {
    throw new RangeError(`${field} must be an integer between ${min} and ${max}.`)
  }
}

function checkSources(sources) {
  if (!Array.isArray(sources) || !sources.length) throw new TypeError('Provide at least one video source.')
  const ids = new Set()
  for (const source of sources) {
    const {id, extension, seconds} = source ?? {}
    if (typeof id !== 'string' || !/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(id) || ids.has(id)) {
      throw new TypeError('Use unique source IDs of 1–64 letters, digits, underscores or hyphens, starting with a letter or digit.')
    }
    if (typeof extension !== 'string' || !/^[a-z0-9]{1,16}$/.test(extension)) {
      throw new TypeError('Use a lowercase extension without a leading dot.')
    }
    if (!Number.isFinite(seconds) || seconds <= 0) throw new TypeError('Source seconds must be finite and positive.')
    ids.add(id)
  }
}

export function makeDataset({count = 100, seed = 42, badPercent = 5, sources} = {}) {
  integer(count, 1, 5000, 'count')
  integer(seed, 0, 2147483647, 'seed')
  integer(badPercent, 0, 100, 'badPercent')
  checkSources(sources)

  const entries = Array.from({length:count}, (_, i) => {
    const {id, extension, seconds} = sources[i % sources.length]
    const shot = String(Math.floor(i / 4) + 1).padStart(4, '0')
    const suffix = suffixes.get(i % 37) ?? ''
    return {name:`S${shot}_T0${i % 4 + 1}${suffix}.${extension}`, source:id, kind:'video', seconds}
  })

  // Partial Fisher–Yates with a local 32-bit generator. Increasing badPercent
  // at the same seed leaves all earlier faults in place and in the same order.
  const indices = entries.map((_, i) => i)
  const total = Math.round(count * badPercent / 100)
  let state = seed
  for (let i = 0; i < total; i++) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    const j = i + Math.floor(state / 0x100000000 * (count - i))
    const entry = entries[indices[j]]
    indices[j] = indices[i]
    entry.kind = faults[i % faults.length]
    entry.seconds = null
    if (entry.kind !== 'truncated') entry.source = null
  }
  return {version:1, seed, badPercent, entries}
}
