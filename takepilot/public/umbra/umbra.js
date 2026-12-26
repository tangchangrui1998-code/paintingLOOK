const video = document.getElementById('screen')
const watch = document.getElementById('watch')
const hint = document.getElementById('hint')
const chapters = [...document.querySelectorAll('.jump')]
const sources = [...document.querySelectorAll('button[data-src]')]
const fullFilm = sources[0]
const notes = {
  'umbra.mp4': 'Compare the two takes of S03 or jump to a shot in the finished film.',
  'moon-a.mp4': 'Take A · Front light reveals the moon’s texture against a bright planet.',
  'moon-b.mp4': 'Take B · We chose the backlit moon for the contrast with the sunrise in S04.',
}
let selected = fullFilm
let request = 0

function followPlayhead() {
  const time = selected===fullFilm ? video.currentTime : 8
  const active = chapters.filter(chapter=>Number(chapter.dataset.time)<=time).pop()
  for (const chapter of chapters) {
    if (chapter===active) chapter.setAttribute('aria-current','true')
    else chapter.removeAttribute('aria-current')
  }
}

function showPlaybackHelp() {
  hint.textContent = 'If playback is unavailable, download the MP4 to watch the film on your device.'
}

function enableControls() {
  watch.hidden = true
  video.controls = true
  video.onclick = null
}

function play(source, start) {
  const turn = ++request
  enableControls()
  if (selected!==source || video.error) {
    selected = source
    video.removeAttribute('poster')
    video.src = './'+source.dataset.src
    video.setAttribute('aria-label', 'UMBRA, '+source.textContent)
    for (const button of sources) button.setAttribute('aria-pressed',String(button===source))
  }
  hint.textContent = notes[source.dataset.src]
  // Setting the default playback start position also works before metadata arrives.
  video.currentTime = start
  followPlayhead()
  video.play().catch(error=>{
    if (turn===request && error.name!=='AbortError') showPlaybackHelp()
  })
  const box = video.getBoundingClientRect()
  if (box.top<0 || box.bottom>window.innerHeight) video.scrollIntoView({block:'start'})
}
// A static poster avoids displaying a loading spinner before anyone asks for video.
video.controls = false
watch.hidden = false
video.onclick = watch.onclick = ()=>play(fullFilm,0)
video.addEventListener('play',enableControls,{once:true})
for (const source of sources) source.onclick = ()=>play(source,0)
for (const chapter of chapters) chapter.onclick = ()=>play(fullFilm,Number(chapter.dataset.time))
video.addEventListener('timeupdate',followPlayhead)
video.addEventListener('seeked',followPlayhead)
video.addEventListener('error',showPlaybackHelp)

const stageButtons = [...document.querySelectorAll('button[data-review]')]
const image = document.getElementById('evidence')
const download = document.getElementById('report-download')
const title = document.getElementById('result-title')
const notesText = document.getElementById('result-notes')
const stages = {
  initial: {
    title:title.textContent, notes:notesText.textContent,
    alt:image.alt, height:Number(image.getAttribute('height')),
    file:'exceptions.csv', label:'Download exceptions CSV'
  },
  final: {
    title:'5 of 5 shots ready',
    notes:'We chose take B, linked S050 to S05 and added two replacement clips. The delivery report lists one pick per shot and keeps all eight filenames for reference.',
    alt:'Final pass. All five shots are ready and no files remain outside the plan.',
    height:1089, file:'delivery-report.csv', label:'Download delivery report CSV'
  }
}
for (const button of stageButtons) {
  button.onclick = ()=>{
    const stage = button.dataset.review
    const data = stages[stage]
    for (const choice of stageButtons) choice.setAttribute('aria-pressed',String(choice===button))
    title.textContent = data.title
    notesText.textContent = data.notes
    download.href = './'+data.file
    download.querySelector('span').textContent = data.label
    image.height = data.height
    image.alt = data.alt
    image.src = './'+stage+'.png'
    document.getElementById('full-image').href = image.src
  }
}
