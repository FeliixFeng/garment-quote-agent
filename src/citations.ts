export interface CitationSource {
  id: string
  title?: string
}

export interface CitationRef {
  number: number
  id: string
  title?: string
}

export interface PreparedAnswer {
  text: string
  refs: CitationRef[]
}

const LEGACY_OR_CURRENT = /\[citation:\s*([^\[\]\r\n]*?)\s*\]|\[([a-z0-9][a-z0-9_-]*)\]/gi
const CITATION_SLOT = (number: number) => `ZHIJIANCITATIONSLOT${number}END`

function escapeAttribute(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

/**
 * Replace model citation markers with inert slots before Markdown parsing.
 * Numbers follow first appearance and repeats share the same reference number.
 */
export function prepareAnswer(raw: string, sources: readonly CitationSource[] = []): PreparedAnswer {
  const byId = new Map(sources.map(source => [source.id, source]))
  const numbered = new Map<string, number>()
  const refs: CitationRef[] = []
  const legacyIds = new Map(sources.map(source => [source.id.toLowerCase(), source.id]))
  const text = raw.replace(LEGACY_OR_CURRENT, (marker, rawCitation: string | undefined, rawLegacy: string | undefined) => {
    let id = rawCitation?.trim() ?? ''
    if (rawLegacy !== undefined) {
      // Older saved answers used bare [card-id] markers. Only hide brackets when
      // that exact id belongs to this turn's retrieved sources; keep other brackets.
      id = legacyIds.get(rawLegacy.toLowerCase()) ?? ''
      if (!id) return marker
    }
    if (!id) return ''
    let number = numbered.get(id)
    if (number === undefined) {
      number = numbered.size + 1
      numbered.set(id, number)
      refs.push({ number, id, title: byId.get(id)?.title })
    }
    return CITATION_SLOT(number)
  })
  return { text, refs }
}

/**
 * Restore only the slots we created; every attribute is escaped before insertion.
 * Run this on HTML that has already been rendered and sanitized.
 */
export function restoreAnswer(html: string, refs: readonly CitationRef[]): string {
  const byNumber = new Map(refs.map(ref => [ref.number, ref]))
  return html.replace(/ZHIJIANCITATIONSLOT(\d+)END/g, (_slot, rawNumber: string) => {
    const ref = byNumber.get(Number(rawNumber))
    if (!ref) return ''
    const title = ref.title?.trim()
    const label = title ? `知识依据 · ${title}` : `引用来源：${ref.id}（本轮未附该知识卡）`
    return `<sup class="citation-ref" title="${escapeAttribute(label)}" data-citation-number="${ref.number}">${ref.number}</sup>`
  })
}

export function citationNumber(refs: readonly CitationRef[], id: string): number | undefined {
  return refs.find(ref => ref.id === id)?.number
}
