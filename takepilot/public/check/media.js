const MAX_ACTIVE = 4
const TIMEOUT_MS = 8000

// Container duration is an upper bound, never evidence of usable footage.
function probe(file, signal) {
  if (!file.size) return null
  return new Promise(resolve => {
    const video = document.createElement('video')
    video.preload = 'metadata'
    let url
    const stop = () => finish(null)
    const timer = setTimeout(stop, TIMEOUT_MS)
    function finish(seconds) {
      clearTimeout(timer)
      signal.removeEventListener('abort', stop)
      video.onloadedmetadata = video.onerror = null
      if (url) {
        video.removeAttribute('src')
        video.load()
        URL.revokeObjectURL(url)
      }
      resolve(seconds)
    }
    signal.addEventListener('abort', stop, {once:true})
    video.onerror = stop
    video.onloadedmetadata = () => {
      const value = video.duration
      const seconds = Math.round(value * 1000) / 1000
      finish(video.videoWidth > 0 && video.videoHeight > 0 &&
        Number.isFinite(value) && value <= 86400 && seconds > 0 ? seconds : null)
    }
    try {
      url = URL.createObjectURL(file)
      video.src = url
    } catch {
      stop()
    }
  })
}

export async function readDurations(files, {signal, onProgress} = {}) {
  const total = files.length
  const results = new Array(total)
  const batch = new AbortController()
  const cancel = () => batch.abort()
  let next = 0, done = 0
  async function worker() {
    while (next < total && !batch.signal.aborted) {
      const index = next++
      results[index] = await probe(files[index], batch.signal)
      if (batch.signal.aborted) return
      onProgress?.(++done, total)
    }
  }
  if (signal?.aborted) cancel()
  else signal?.addEventListener('abort', cancel, {once:true})
  try {
    await Promise.all(Array.from({length:Math.min(MAX_ACTIVE, total)}, worker))
    if (batch.signal.aborted) throw new DOMException('Duration check canceled.', 'AbortError')
    return results
  } finally {
    signal?.removeEventListener('abort', cancel)
    cancel() // Also release other in-flight probes if the caller's progress handler fails.
  }
}
