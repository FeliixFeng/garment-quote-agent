export type Knowledge = {
  id: string
  title: string
  text: string
  source: string
  score?: number
}

export type BudgetStatus = 'within_budget' | 'over_budget' | 'not_provided'

export type Product = {
  id?: string
  name: string
  price: number
  fiber: string
  care?: string
  source: string
  budget_status?: BudgetStatus
  over_budget?: boolean
  tags?: string[]
}

export type Turn = {
  id: number
  user_text: string
  assistant_text: string
  image_name?: string | null
  knowledge: Knowledge[]
  products?: Product[]
  created_at?: string
  turn_index: number
}

export type ConsultResponse = {
  answer: string
  knowledge: Knowledge[]
  products?: Product[]
  image_name?: string | null
  detail?: string
  session_id: string
  session_title?: string
  needs_clarification?: boolean
}
