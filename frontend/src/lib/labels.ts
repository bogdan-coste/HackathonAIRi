/** Display helpers: branch names, role names, dates, and status tones. */

import type { Branch, ContractStatus, DocumentType, Role } from './types'
import type { Lang } from './i18n'
import { translate } from './i18n'

export const BRANCH_LABEL: Record<Branch, string> = {
  BUCURESTI: 'București',
  CLUJ_NAPOCA: 'Cluj-Napoca',
  TIMISOARA: 'Timișoara',
  PITESTI: 'Pitești',
  BUZAU: 'Buzău',
}

/** Short form for the mission bar badge. */
export const BRANCH_SHORT: Record<Branch, string> = {
  BUCURESTI: 'B',
  CLUJ_NAPOCA: 'CJ',
  TIMISOARA: 'TM',
  PITESTI: 'PT',
  BUZAU: 'BZ',
}

export function branchLabel(branch: Branch | null | undefined): string {
  if (!branch) return '—'
  return BRANCH_LABEL[branch] ?? String(branch).replace(/_/g, ' ')
}

const ROLE_LABELS: Record<Lang, Record<Role, string>> = {
  ro: {
    ADMIN: 'Administrator',
    COORDONATOR_FILIALA: 'Coordonator filială',
    RESPONSABIL_VOLUNTARI: 'Responsabil voluntari',
    FINANCIAR: 'Financiar',
    EDITOR_CURS: 'Editor cursuri',
    EDITOR_STIRI: 'Editor știri',
    STAFF_EVENIMENT: 'Staff eveniment',
    VOLUNTAR: 'Voluntar',
    PARTICIPANT: 'Participant',
  },
  en: {
    ADMIN: 'Administrator',
    COORDONATOR_FILIALA: 'Branch coordinator',
    RESPONSABIL_VOLUNTARI: 'Volunteer officer',
    FINANCIAR: 'Finance',
    EDITOR_CURS: 'Course editor',
    EDITOR_STIRI: 'News editor',
    STAFF_EVENIMENT: 'Event staff',
    VOLUNTAR: 'Volunteer',
    PARTICIPANT: 'Participant',
  },
}

export function roleLabel(role: Role, lang: Lang): string {
  return ROLE_LABELS[lang][role] ?? role
}

export function docLabel(docType: DocumentType, lang: Lang): string {
  return translate(lang, `doc_${docType}`)
}

export function statusLabel(status: ContractStatus, lang: Lang): string {
  return translate(lang, `status_${status}`)
}

export type Tone = 'ok' | 'warn' | 'bad' | 'live' | 'idle'

export function statusTone(status: ContractStatus): Tone {
  switch (status) {
    case 'SIGNED':
    case 'ACTIVE':
      return 'ok'
    case 'GENERATED':
      return 'live'
    case 'DRAFT':
      return 'warn'
    case 'ENDED':
      return 'idle'
    default:
      return 'idle'
  }
}

const LOCALES: Record<Lang, string> = { ro: 'ro-RO', en: 'en-GB' }

export function formatDate(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso.slice(0, 10)
  return new Intl.DateTimeFormat(LOCALES[lang], {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  }).format(date)
}

export function formatDateTime(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat(LOCALES[lang], {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function formatNumber(value: number, lang: Lang): string {
  return new Intl.NumberFormat(LOCALES[lang]).format(value)
}

export function formatMoney(value: number, lang: Lang): string {
  return `${new Intl.NumberFormat(LOCALES[lang], {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)} RON`
}

/** `Ana Maria Popescu` → `Ana`. */
export function firstName(name: string): string {
  const trimmed = name.trim()
  if (!trimmed) return ''
  return trimmed.split(/\s+/)[0]
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '—'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
}

export function todayIso(): string {
  return new Date().toISOString().slice(0, 10)
}

/** Age in whole years, matching the backend's `validation.age_on`. */
export function ageOn(birthDateIso: string): number {
  const birth = new Date(birthDateIso)
  if (Number.isNaN(birth.getTime())) return 0
  const today = new Date()
  const hadBirthday =
    today.getMonth() > birth.getMonth() ||
    (today.getMonth() === birth.getMonth() && today.getDate() >= birth.getDate())
  return today.getFullYear() - birth.getFullYear() - (hadBirthday ? 0 : 1)
}
