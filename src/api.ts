// Thin HTTP client. No business rules live here; the backend owns validation and state.
import type { Case, CaseList, ConfirmResponse, DecisionId, OrderMeta, Sample, SubmitEvidenceResponse, ViewId } from './models'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch {
    throw new ApiError(0, '无法连接本地后端服务，请确认服务正在运行后重试。')
  }
  let payload: unknown = null
  try { payload = await response.json() } catch { /* non-JSON error bodies */ }
  if (!response.ok) {
    const detail = (payload as { detail?: unknown } | null)?.detail
    const message = typeof detail === 'string' && detail
      ? detail
      : Array.isArray(detail) ? '提交内容格式有误，请检查必填项。' : `请求未完成（HTTP ${response.status}）。`
    throw new ApiError(response.status, message)
  }
  return payload as T
}

export const getHealth = () => request<Record<string, unknown>>('/api/health')
export const getOrder = () => request<OrderMeta>('/api/order')
export const getSamples = () => request<{ items: Sample[] }>('/api/samples')
export const listCases = (q = '', status = '') => {
  const params = new URLSearchParams()
  if (q.trim()) params.set('q', q.trim())
  if (status) params.set('status', status)
  const suffix = params.size ? `?${params.toString()}` : ''
  return request<CaseList>(`/api/inspections${suffix}`)
}
export const createCase = (garmentId: string) => request<Case>('/api/inspections', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ garment_id: garmentId }),
})
export const getCase = (id: string) => request<Case>(`/api/inspections/${encodeURIComponent(id)}`)
export const getReport = (reportNo: string) => request<Case>(`/api/reports/${encodeURIComponent(reportNo)}`)
export const submitEvidence = (caseId: string, view: ViewId, note: string, image: Blob, filename: string, garmentId: string) => {
  const form = new FormData()
  form.append('view', view)
  form.append('note', note)
  form.append('garment_id', garmentId)
  form.append('image', image, filename)
  return request<SubmitEvidenceResponse>(`/api/inspections/${encodeURIComponent(caseId)}/evidence`, { method: 'POST', body: form })
}
export const confirmCase = (caseId: string, decision: DecisionId, confirmer: string, reason: string) =>
  request<ConfirmResponse>(`/api/inspections/${encodeURIComponent(caseId)}/confirm`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ decision, confirmer, reason }),
  })
export const sampleImageUrl = (id: string) => `/api/samples/${encodeURIComponent(id)}/image`
export const sampleImage = async (id: string) => {
  const response = await fetch(sampleImageUrl(id))
  if (!response.ok) throw new ApiError(response.status, '教学样图加载失败。')
  return response.blob()
}
