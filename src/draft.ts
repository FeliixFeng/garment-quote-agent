import { reactive } from 'vue'

/** A handoff between the homepage prompt and the consultation desk. Never persisted. */
export interface ConsultationDraft {
  message: string
  image: File | null
}

export const consultationDraft = reactive<ConsultationDraft>({
  message: '',
  image: null,
})
