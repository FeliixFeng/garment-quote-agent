// Types mirror the fastAPI payloads in src/garment_quote_agent/{main,rules,storage}.py.
export type ViewId = 'front' | 'back'
export type QualityId = 'clear' | 'blurry' | 'partial' | 'unclear'
export type DefectType = 'stain' | 'tear_or_hole' | 'open_seam' | 'missing_or_broken_button' | 'loose_thread' | 'other'
export type Severity = 'minor' | 'major' | 'unknown'
export type Zone = 'primary' | 'secondary' | 'unknown'
export type AdviceId = 'awaiting_evidence' | 'manual_review' | 'rework' | 'downgrade' | 'release'
export type CaseStatus = 'collecting' | 'manual_review' | 'awaiting_confirmation' | 'archived'
export type DecisionId = 'rework' | 'downgrade' | 'release'

export type AdviceOutcome = {
  id: AdviceId
  label: string
  advice_label?: string
  next?: string
  handoff?: string
}

export type RuleDef = {
  id: string
  title: string
  advice: AdviceId
  condition: string
  explanation: string
}

export type Option = { id: string; label: string; description: string }

export type Order = { id: string; style_no: string; name: string; batch: string; grade: string; customer: string }
export type Garment = { label: string; description: string }
export type RulesetInfo = { id: string; version: string; label: string; source: string }

export type OrderMeta = {
  order: Order
  garment: Garment
  ruleset: RulesetInfo
  notice: string
  views: Option[]
  quality: Option[]
  defect_types: Array<Option & { care: string }>
  severities: Option[]
  zones: Option[]
  dispositions: AdviceOutcome[]
  rules: RuleDef[]
}

export type Sample = { id: string; file: string; view: ViewId; mime: string; case: string; title: string; hint: string; garment_id: string; garment_code: string }

export type Defect = {
  type: DefectType
  zone: Zone
  severity: Severity
  description: string
  type_label: string
  severity_label: string
  zone_label: string
}

export type Evidence = {
  id: number
  garment_id: string
  garment_code?: string | null
  view: ViewId
  quality: QualityId
  summary: string
  defects: Defect[]
  note: string
  original_name: string
  mime: string
  size_bytes: number
  sha256: string
  observation_model: string
  created_at: string
  image_url: string
  view_label?: string
  quality_label?: string
}

export type RetrievalCard = { id?: string; title?: string; text?: string; source?: string; score?: number }

export type Retrieval = {
  status: 'pending' | 'ready' | 'degraded' | 'not_needed' | string
  for_advice?: AdviceId
  cards: RetrievalCard[]
  message?: string
}

export type Advice = {
  advice: AdviceId
  label: string
  summary: string
  next_step: string
  rule_ids: string[]
  rules?: RuleDef[]
  evidence_complete: boolean
  identity_ok?: boolean
  identity_message?: string
  missing_views?: ViewId[]
  missing_view_labels: string[]
  can_confirm: boolean
  ruleset?: RulesetInfo
  notice?: string
  retrieval?: Retrieval
}

export type Confirmation = {
  confirmer: string
  decision: DecisionId
  decision_label?: string
  reason: string
  confirmed_at: string
  changed_from_advice: boolean
}

export type Case = OrderMeta & {
  id: string
  case_no: string
  garment_id: string
  garment_code: string | null
  identity_ok: boolean
  status: CaseStatus
  ruleset: RulesetInfo
  advice: Advice
  confirmation: Confirmation | null
  evidence: Evidence[]
  report_no: string | null
  created_at: string
  updated_at: string
  status_label: string
  actual_decision: DecisionId | null
  actual_label: string | null
  next_step: string | null
  handoff: string | null
  archived_at?: string
}

export type CaseSummary = {
  id: string
  case_no: string
  garment_id?: string
  garment_code?: string | null
  status: CaseStatus
  created_at: string
  updated_at: string
  order: Order
  advice: AdviceId | null
  advice_label: string | null
  summary: string
  valid_count: number
  attempts: number
  confirmation: Confirmation | null
  report_no: string | null
}

export type CaseList = { items: CaseSummary[]; total: number; counts: Record<CaseStatus, number> }
export type SubmitEvidenceResponse = { case: Case; attempt: Evidence }
export type ConfirmResponse = { report_no: string; case: Case }

export const STATUS_LABELS: Record<CaseStatus, string> = {
  collecting: '待补证',
  manual_review: '转现场复核',
  awaiting_confirmation: '待人工确认',
  archived: '已归档',
}

export const ADVICE_LABELS: Record<AdviceId, string> = {
  awaiting_evidence: '待补证',
  manual_review: '转现场复核',
  rework: '建议返工',
  downgrade: '建议降级',
  release: '建议放行',
}

export const STATUS_TONE: Record<CaseStatus, 'muted' | 'warning' | 'accent' | 'success'> = {
  collecting: 'muted',
  manual_review: 'warning',
  awaiting_confirmation: 'accent',
  archived: 'success',
}
