import sizes from './movie-sizes.js'
export const isMovie = path => Object.hasOwn(sizes,path)

export function byteRange(header,size) {
  const parts=/^bytes=(\d*)-(\d*)$/.exec(header)
  if (!parts||(!parts[1]&&!parts[2])) return null
  const start=parts[1]?Number(parts[1]):Math.max(0,size-Number(parts[2]))
  const end=parts[1]&&parts[2]?Math.min(Number(parts[2]),size-1):size-1
  return start<=end?{start,end}:null
}

// Some static asset servers ignore Range. Chromium then reports a seekable
// interval of zero. Keep native 206s intact and stream only the requested
// window for a full 200 response, without buffering a whole movie in memory.
export async function serveMovie(request,assets) {
  const source=await assets.fetch(request)
  if(source.status!==200 || !source.body || source.headers.get('content-encoding'))return source
  const length=Number(source.headers.get('content-length')??sizes[new URL(request.url).pathname])
  if (!Number.isSafeInteger(length) || !length) return source
  const headers=new Headers(source.headers)
  headers.set('Accept-Ranges','bytes')
  const range=request.headers.get('Range')
  if(!range || request.method!=='GET')return new Response(source.body,{headers})
  const validator=request.headers.get('If-Range')
  if(validator && ![headers.get('ETag'),headers.get('Last-Modified')].includes(validator)){
    return new Response(source.body,{headers})
  }
  const bounds=byteRange(range,length)
  if(!bounds){
    source.body.cancel().catch(()=>{})
    return new Response(null,{status:416,headers:{'Content-Range':'bytes */'+length}})
  }
  const {start,end}=bounds
  const count=end-start+1
  headers.set('Content-Range','bytes '+start+'-'+end+'/'+length)
  headers.set('Content-Length',String(count))
  if(count===length)return new Response(source.body,{status:206,headers})
  let offset=0
  const reader=source.body.getReader()
  const body=new ReadableStream({
    async pull(controller){
      while(offset<=end){
        const {value:bytes,done}=await reader.read()
        if(done)throw new Error('Truncated video stream')
        const first=Math.max(0,start-offset)
        const last=Math.min(bytes.length,end+1-offset)
        offset+=bytes.length
        if(first<last){
          controller.enqueue(bytes.subarray(first,last))
          if(offset>end){
            controller.close()
            await reader.cancel()
          }
          return
        }
      }
    },
    cancel(reason){return reader.cancel(reason)}
  })
  if(typeof FixedLengthStream==='undefined')return new Response(body,{status:206,headers})
  const pipe=new FixedLengthStream(count)
  body.pipeTo(pipe.writable).catch(()=>{})
  return new Response(pipe.readable,{status:206,headers})
}
