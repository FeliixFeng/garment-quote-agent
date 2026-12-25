import type { AdviceId, CaseStatus, DecisionId } from './models'

export function formatTime(iso: string | null | undefined, withDate = true): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const opts: Intl.DateTimeFormatOptions = withDate
    ? { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }
    : { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }
  return d.toLocaleString('zh-CN', opts)
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** A display-only mapping for the recommendation chip. */
export function adviceTone(id: AdviceId | null | undefined): 'muted' | 'warning' | 'accent' | 'success' | 'danger' {
  switch (id) {
    case 'rework': return 'danger'
    case 'downgrade': return 'accent'
    case 'release': return 'success'
    case 'manual_review': return 'warning'
    default: return 'muted'
  }
}

export const QUALITY_TONE: Record<string, 'success' | 'danger'> = {
  clear: 'success', blurry: 'danger', partial: 'danger', unclear: 'danger',
}

export const STATUS_DESCRIPTIONS: Record<CaseStatus, string> = {
  collecting: '等待正、背面清晰有效照片。先取证，后建议。',
  manual_review: '超出照片规则可安全建议范围，转人工现场复核；本工作台不出单。',
  awaiting_confirmation: '已有处置建议，等待质检员核对实物后确认。建议不等于正式处置。',
  archived: '人工已确认并归档；处置单只读，不再接受照片或改判。',
}

export const DECISION_ORDER: DecisionId[] = ['release', 'rework', 'downgrade']

export function decisionHint(id: DecisionId, recommended: AdviceId): string {
  if (id === 'downgrade') return '仅在质量 / 业务明确批准可接收后采用；须写明批准依据或接收用途。'
  if (id !== recommended) return '与处置建议不同：须写明改判的核对依据。'
  return '采用当前处置建议，仍须填写核对情况或处置理由。'
}

export function fileProblem(file: File | null): string | null {
  if (!file) return null
  if (!['image/png', 'image/jpeg', 'image/webp', 'image/gif'].includes(file.type)) return '仅支持 PNG、JPEG、WEBP 或 GIF 图片。'
  if (file.size === 0) return '图片文件为空，请重新选择。'
  if (file.size > 8 * 1024 * 1024) return '单张照片不能超过 8 MB。'
  return null
}
