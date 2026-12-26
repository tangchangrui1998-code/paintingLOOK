import { localTime, type Forum } from '../api'

interface Receipt {
  domain: string | null
  started: string
  ok: boolean
  examined: number | null
  added: number | null
  last_success: string | null
  success_domain: string | null
  limited?: string[]
  truncated?: boolean
  failure?: string
  retry_at?: string
  skipped?: number
  interrupted?: string
  completed?: number
  planned?: number
}

export interface Coverage {
  available: string[]
  forums?: Forum[]
  enabled: string[] | null
  scopes: Record<string, Record<string, Receipt>>
}

export function scopeName(scope: string | null) {
  if (!scope) return '领域未记录'
  return scope === 'all' ? '全部领域' : scope
}

// Evaluate calendar days in the same timezone as /api/status.today.
function age(when: string, today?: string) {
  if (!today) return 0
  const day = 86400000
  const distance = Date.parse(today) / day - Math.floor((Date.parse(when) + 8 * 3600000) / day)
  return Number.isFinite(distance) && distance >= 0 ? distance : null
}

function failureHint(code?: string) {
  if (code === 'TimeoutError') return '请求超时，请检查网络后重试。'
  if (code === 'URLError' || code === 'ConnectionError') return '连接失败，请检查本机网络。'
  if (code === 'HTTP 429') return 'HTTP 429 · 请求受限，稍后再试。'
  if (code === 'Cooldown') return '仍在等待期，本次未向社区发送请求。'
  if (code?.startsWith('HTTP ')) return code + ' · 请核对来源可用性。'
  if (code === 'ValueError' || code === 'JSONDecodeError') return '未能解析来源内容，请核对原始记录。'
  return '未完成采集，请核对原始记录。'
}

export function diagnose(data: Coverage, scope: string, today?: string) {
  return data.available.flatMap(source => {
    const forum = data.forums?.find(f => f.source === source)
    if (forum && scope !== 'latest' && scope !== 'all' && scope !== forum.domain) return []
    const receipt = data.scopes[scope]?.[source]
    const disabled = data.enabled?.includes(source) === false
    const notes: string[] = []
    let label = '采集成功'
    let tone = 'ok'
    if (!receipt) {
      label = '暂无记录'
      tone = 'partial'
      if (!disabled && data.enabled) notes.push('当前范围没有采集记录。请核对采集领域。')
    } else if (!disabled) {
      const elapsed = receipt.last_success ? age(receipt.last_success, today) : null
      const limited = (receipt.limited || []).filter(name => scope === 'latest' || scope === 'all' || scope === name)
      if (receipt.skipped) {
        tone = 'partial'
        label = '部分跳过'
        notes.push('已跳过 ' + receipt.skipped + ' 条异常记录。')
      }
      if (receipt.truncated || limited.length) {
        tone = 'partial'
        label = '采样受限'
        if (forum) notes.push('RSS 已达单页 30 个主题的检查上限，可能遗漏较早的讨论。')
        else if (receipt.truncated) notes.push('Atom 列表已截断至 100 条，仅作竞品参考。')
        else notes.push(limited.join('、') + '可能截断。可缩短回看天数后复查近期线索。')
      }
      if (receipt.last_success && elapsed === null) {
        label = '时间异常'
        tone = 'partial'
        notes.push('成功时间无法核对，请检查本机日期。')
      } else if (typeof elapsed === 'number' && elapsed > 1) {
        tone = 'partial'
        label = '已过期'
        notes.push('距最近成功已 ' + elapsed + ' 天。')
      }
      if (!receipt.ok) {
        tone = 'error'
        label = receipt.failure === 'Cooldown' ? '暂缓请求' : receipt.examined || receipt.added ? '部分保留' : '采集失败'
        if (receipt.interrupted) {
          notes.push(receipt.interrupted+'中断，已完成 '+receipt.completed+'/'+receipt.planned+' 组。')
        }
        notes.push(failureHint(receipt.failure))
        if (receipt.retry_at && Number.isFinite(Date.parse(receipt.retry_at))) {
          notes.push('本次限流至北京时间 ' + localTime(receipt.retry_at) + '。')
        }
      } else if (receipt.examined === 0) {
        notes.push('本次没有匹配的线索。')
      }
    }
    return [{source, forum, receipt, notes, label:disabled ? '未启用' : label, tone:disabled ? '' : tone,
      disabled, needsCheck:!disabled && tone !== 'ok'}]
  })
}
