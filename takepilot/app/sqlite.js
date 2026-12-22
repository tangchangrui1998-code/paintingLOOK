import {DatabaseSync} from 'node:sqlite'
import {readFileSync,mkdirSync} from 'node:fs'
export function connect(file='private/preview.sqlite'){
  if(file!==':memory:') mkdirSync('private',{recursive:true,mode:0o700})
  const sqlite=new DatabaseSync(file)
  sqlite.exec(readFileSync('schema.sql','utf8'))
  return {
    sqlite,
    prepare(query){
      const stmt=sqlite.prepare(query)
      return {run:()=>stmt.run(),bind:(...values)=>({run:()=>stmt.run(...values)})}
    }
  }
}
