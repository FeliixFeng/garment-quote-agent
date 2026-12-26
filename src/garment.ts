// Pure helpers for the same-garment entry on the home page. The backend remains
// the authority: it re-validates the garment id and checks it against the case.
export const GARMENT_LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ'

export function normalizeGarment(raw: string): string {
  return raw.trim().toUpperCase()
}

/** Returns the normalized single-garment id, or '' with a user-facing reason. */
export function parseGarmentEntry(raw: string): { gid: string; error: string } {
  const gid = normalizeGarment(raw)
  if (!gid) return { gid: '', error: '请先填写这件样衣内领标上的件号字母（如 A、B、C）。' }
  if (!/^[A-Z]$/.test(gid) || !GARMENT_LETTERS.includes(gid)) {
    return { gid: '', error: '件号应为单个字母（A–Z，不含 I、O）；它来自内领标 SH-101-件号，不是款号或批次。' }
  }
  return { gid, error: '' }
}

/** Samples are only offered for the bound garment and the requested view. */
export function samplesForGarment<T extends { garment_id: string; view: string }>(samples: T[], garmentId: string, view: string): T[] {
  if (!garmentId) return []
  return samples.filter(s => s.garment_id === garmentId && s.view === view)
}

/** Display code for a bound garment; legacy rows have no physical binding. */
export function garmentCode(garmentId: string): string | null {
  if (!garmentId || garmentId === 'legacy-unbound') return null
  return `SH-101-${garmentId}`
}
