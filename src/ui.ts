import type { AdviceId, DecisionId } from './models'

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

export const DECISION_ORDER: DecisionId[] = ['release', 'rework', 'downgrade']

export function fileProblem(file: File | null): string | null {
  if (!file) return null
  if (!['image/png', 'image/jpeg', 'image/webp', 'image/gif'].includes(file.type)) return '仅支持 PNG、JPEG、WEBP 或 GIF 图片。'
  if (file.size === 0) return '图片文件为空，请重新选择。'
  if (file.size > 8 * 1024 * 1024) return '单张照片不能超过 8 MB。'
  return null
}
