export type ServiceName = 'chat' | 'embedding'
export type ServiceStatus = 'reachable' | 'unreachable' | 'unconfigured'
export type ServiceState = ServiceStatus | 'checking' | 'unknown'

export type Health = {
  chat?: boolean
  embedding?: boolean
  chat_status?: ServiceStatus
  embedding_status?: ServiceStatus
  chat_error?: string
  embedding_error?: string
  chat_model?: string
  embedding_model?: string
  embedding_dimensions?: number
  checked_at?: string
  cached?: boolean
}

export function serviceState(health: Health | null, service: ServiceName, failed = false): ServiceState {
  if (failed) return 'unknown'
  if (!health) return 'checking'
  const status = health[`${service}_status`]
  if (status === 'reachable' || status === 'unreachable' || status === 'unconfigured') return status
  return health[service] ? 'reachable' : 'unknown'
}

export function healthDetail(health: Health | null, service: ServiceName, failed = false): string {
  const state = serviceState(health, service, failed)
  const isChat = service === 'chat'
  if (state === 'checking') return '正在请求 /api/health 检查服务状态。'
  if (state === 'unknown') return '未能获取服务状态，请确认本地后端是否正在运行。'
  if (!health) return ''
  const notes: string[] = []
  if (state === 'unconfigured') {
    notes.push(isChat ? '尚未填写聊天模型的 API 密钥或模型配置。' : '尚未填写 Embedding 服务地址或模型配置。')
  } else if (state === 'unreachable') {
    const failure = isChat ? health.chat_error : health.embedding_error
    notes.push(failure || '服务探测未成功。')
  } else if (isChat) {
    notes.push(`聊天模型：${health.chat_model || '已配置'}。仅验证连通性，不代表所有输出质量。`)
  } else {
    const dimensions = health.embedding_dimensions ? `，向量维度 ${health.embedding_dimensions}` : ''
    notes.push(`Embedding 模型：${health.embedding_model || '已配置'}${dimensions}。`)
  }
  if (health.checked_at && !Number.isNaN(new Date(health.checked_at).getTime())) {
    const checked = new Date(health.checked_at).toLocaleTimeString('zh-CN', { hour12: false })
    notes.push(`检查于 ${checked}${health.cached ? '（缓存结果，最多 60 秒有效）' : ''}`)
  }
  return notes.join(' ')
}
