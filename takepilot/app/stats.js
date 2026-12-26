import {readFileSync} from 'node:fs'
import {connect} from './sqlite.js'
const {sqlite}=connect()
console.table(sqlite.prepare(readFileSync('report.sql','utf8')).all())
console.table(sqlite.prepare(readFileSync('usage.sql','utf8')).all())
sqlite.close()
