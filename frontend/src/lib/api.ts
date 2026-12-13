/**
 * Typed client for the existing FastAPI backend.
 *
 * Every path here already exists on the server (`src/hackathon/api`). The
 * Streamlit UI reached them through `hackathon/ui/api_client.py`; this module
 * is the same contract for the React workspace.
 */

import type {
  AuditLogPublic,
  Branch,
  ChatResponse,
  ChatStatusResponse,
  ChatTurn,
  CourseCompleteResult,
  CoursePublic,
  DemoUserPublic,
  DocumentSearchResult,
  DocumentTemplatePublic,
  DocumentType,
  EventCheckinResult,
  EventPublic,
  ExpensePublic,
  GenerateDocumentRequest,
  GeneratedDocumentPublic,
  MetaConfigResponse,
  NewsPublic,
  OnboardingLinkPublic,
  ParentalConsentPublic,
  PointsBalance,
  PolicySettingPublic,
  Role,
  SignupRequest,
  SpaceQuiz,
  SpaceQuizResult,
  TokenResponse,
  UserPointsResponse,
  UserPublic,
  VolunteerCreateRequest,
  VolunteerHoursPublic,
  VolunteerHoursSummary,
} from './types'

/**
 * The backend listens on 8001 locally (port 8000 is taken by another app in
 * this repo's `.env`). Override with `VITE_API_URL` when deploying.
 */
export const API_BASE = (
  import.meta.env.VITE_API_URL ?? 'http://localhost:8001'
).replace(/\/+$/, '')

export const TOKEN_STORAGE_KEY = 'rospin.session.token'

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export class NetworkError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'NetworkError'
  }
}

export interface RequestOptions {
  token?: string | null
  json?: unknown
  form?: FormData
  params?: Record<string, string | number | boolean | null | undefined>
  signal?: AbortSignal
}

function buildUrl(
  path: string,
  params?: RequestOptions['params'],
): string {
  const url = new URL(`${API_BASE}${path.startsWith('/') ? path : `/${path}`}`)
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === '') continue
      url.searchParams.set(key, String(value))
    }
  }
  return url.toString()
}

/** Turn a FastAPI error body into one readable line-per-field message. */
async function describeError(response: Response): Promise<string> {
  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    try {
      body = await response.text()
    } catch {
      body = null
    }
  }

  const detail =
    body && typeof body === 'object' && 'detail' in body
      ? (body as { detail: unknown }).detail
      : body

  if (typeof detail === 'string' && detail.trim()) return detail

  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const record = detail as Record<string, unknown>
    if (typeof record.message === 'string') return record.message
    return JSON.stringify(detail)
  }

  if (Array.isArray(detail)) {
    const lines = detail.map((item: unknown) => {
      if (!item || typeof item !== 'object') return String(item)
      const entry = item as { loc?: unknown[]; msg?: string }
      const location = (entry.loc ?? [])
        .filter((part) => !['body', 'query', 'path'].includes(String(part)))
        .join('.')
      const message = String(entry.msg ?? 'Valoare invalidă').replace(
        /^Value error, /,
        '',
      )
      return location ? `${location}: ${message}` : message
    })
    return lines.map((line) => `• ${line}`).join('\n')
  }

  return `Cererea a eșuat (${response.status}).`
}

async function request<T>(
  method: string,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.token) headers.Authorization = `Bearer ${options.token}`

  let body: BodyInit | undefined
  if (options.form) {
    body = options.form
  } else if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.json)
  }

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.params), {
      method,
      headers,
      body,
      signal: options.signal,
    })
  } catch (error) {
    // A cancelled request is not a failure: the caller aborted deliberately
    // (component unmounted, filter changed) and must not see an error state.
    if (options.signal?.aborted) {
      throw new DOMException('Request aborted', 'AbortError')
    }
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new NetworkError(
      `Nu pot contacta API-ul la ${API_BASE}. Pornește serverul cu \`uv run uvicorn hackathon.api.main:app --port 8001\`.`,
    )
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      await describeError(response),
    )
  }

  if (response.status === 204) return undefined as T

  const text = await response.text()
  if (!text) return undefined as T
  return JSON.parse(text) as T
}

/** Absolute URL for a server-provided path such as `downloadUrl`. */
export function absoluteUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
}

/** Download a protected binary endpoint and hand it to the browser. */
export async function downloadFile(
  path: string,
  token: string | null,
  filename: string,
  params?: RequestOptions['params'],
): Promise<void> {
  let response: Response
  try {
    response = await fetch(buildUrl(path, params), {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
  } catch {
    throw new NetworkError(`Nu pot contacta API-ul la ${API_BASE}.`)
  }
  if (!response.ok) {
    throw new ApiError(response.status, await describeError(response))
  }
  const blob = await response.blob()
  const objectUrl = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  // Give the browser a beat to start the transfer before revoking.
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 4000)
}

/** Fetch a protected binary endpoint as an object URL (for previews). */
export async function fetchObjectUrl(
  path: string,
  token: string | null,
  params?: RequestOptions['params'],
): Promise<string> {
  let response: Response
  try {
    response = await fetch(buildUrl(path, params), {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
  } catch {
    throw new NetworkError(`Nu pot contacta API-ul la ${API_BASE}.`)
  }
  if (!response.ok) {
    throw new ApiError(response.status, await describeError(response))
  }
  return URL.createObjectURL(await response.blob())
}

/* ------------------------------------------------------------------ *
 * Auth
 * ------------------------------------------------------------------ */

export const auth = {
  demoUsers: () => request<DemoUserPublic[]>('GET', '/auth/demo-users'),
  demoLogin: (username: string) =>
    request<TokenResponse>('POST', '/auth/demo-login', { json: { username } }),
  login: (username: string, password: string) =>
    request<TokenResponse>('POST', '/auth/login', {
      json: { username, password },
    }),
  signup: (payload: SignupRequest) =>
    request<UserPublic>('POST', '/auth/signup', { json: payload }),
  me: (token: string) => request<UserPublic>('GET', '/auth/me', { token }),
  logout: (token: string) => request<void>('POST', '/auth/logout', { token }),
}

export const meta = {
  config: () => request<MetaConfigResponse>('GET', '/meta/config'),
}

/* ------------------------------------------------------------------ *
 * Documents
 * ------------------------------------------------------------------ */

export const documents = {
  list: (
    token: string,
    filters?: { userId?: number; createdBy?: number; docType?: DocumentType },
  ) =>
    request<GeneratedDocumentPublic[]>('GET', '/documents', {
      token,
      params: {
        user_id: filters?.userId,
        created_by: filters?.createdBy,
        doc_type: filters?.docType,
      },
    }),
  search: (token: string, q: string, limit?: number) =>
    request<DocumentSearchResult[]>('GET', '/documents/search', {
      token,
      params: { q, limit },
    }),
  templates: (token: string, includeHistory = false) =>
    request<DocumentTemplatePublic[]>('GET', '/documents/templates', {
      token,
      params: { include_history: includeHistory },
    }),
  generate: (token: string, payload: GenerateDocumentRequest) =>
    request<GeneratedDocumentPublic[]>('POST', '/documents/generate', {
      token,
      json: payload,
    }),
  selfGenerate: (token: string, payload: GenerateDocumentRequest) =>
    request<GeneratedDocumentPublic[]>('POST', '/documents/self-generate', {
      token,
      json: payload,
    }),
  updateStatus: (token: string, docId: number, status: string) =>
    request<GeneratedDocumentPublic>('PATCH', `/documents/${docId}/status`, {
      token,
      json: { status },
    }),
  signedUpload: (token: string, docId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<GeneratedDocumentPublic>(
      'POST',
      `/documents/${docId}/signed-upload`,
      { token, form },
    )
  },
  volunteers: (
    token: string,
    params?: { q?: string; limit?: number; offset?: number },
  ) =>
    request<UserPublic[]>('GET', '/documents/volunteers', { token, params }),
  volunteer: (token: string, userId: number) =>
    request<UserPublic>('GET', `/documents/volunteers/${userId}`, { token }),
  createVolunteer: (token: string, payload: VolunteerCreateRequest) =>
    request<UserPublic>('POST', '/documents/volunteers', {
      token,
      json: payload,
    }),
  coordinators: (
    token: string,
    params?: { q?: string; limit?: number; offset?: number },
  ) => request<UserPublic[]>('GET', '/documents/coordinators', { token, params }),
  onboardingLink: (token: string, branch: Branch) =>
    request<OnboardingLinkPublic>('POST', '/documents/onboarding-links', {
      token,
      json: { branch },
    }),
  onboardingSubmit: (token: string, payload: VolunteerCreateRequest) =>
    request<UserPublic>('POST', `/documents/onboarding/${token}`, {
      json: payload,
    }),
  hours: (token: string, userId: number) =>
    request<VolunteerHoursSummary>(
      'GET',
      `/documents/users/${userId}/hours`,
      { token },
    ),
  logHours: (
    token: string,
    userId: number,
    payload: {
      activityDate: string
      hours: number
      activityDescription: string
      responsibilities?: string
      competenciesAcquired?: string
      evaluation?: string
    },
  ) =>
    request<VolunteerHoursPublic>(
      'POST',
      `/documents/users/${userId}/hours`,
      { token, json: payload },
    ),
  parentalConsent: (token: string, userId: number) =>
    request<ParentalConsentPublic>(
      'GET',
      `/documents/users/${userId}/parental-consent`,
      { token },
    ),
  saveParentalConsent: (
    token: string,
    userId: number,
    payload: {
      parentName: string
      parentCnp?: string
      parentContact?: string
      consentGiven?: boolean
    },
  ) =>
    request<ParentalConsentPublic>(
      'PUT',
      `/documents/users/${userId}/parental-consent`,
      { token, json: payload },
    ),
  settings: (token: string) =>
    request<PolicySettingPublic[]>('GET', '/documents/settings', { token }),
  updateSetting: (token: string, key: string, value: string) =>
    request<PolicySettingPublic>(
      'PATCH',
      `/documents/settings/${encodeURIComponent(key)}`,
      { token, json: { value } },
    ),
  uploadTemplate: (
    token: string,
    docType: DocumentType,
    file: File,
    meta: { title?: string; description?: string },
  ) => {
    const form = new FormData()
    form.append('file', file)
    if (meta.title) form.append('title', meta.title)
    if (meta.description) form.append('description', meta.description)
    return request<DocumentTemplatePublic>(
      'POST',
      `/documents/templates/${docType}/upload`,
      { token, form },
    )
  },
}

/* ------------------------------------------------------------------ *
 * Platform
 * ------------------------------------------------------------------ */

export const platform = {
  expenses: (token: string) =>
    request<ExpensePublic[]>('GET', '/platform/expenses', { token }),
  createExpense: (
    token: string,
    payload: {
      amount: number
      description: string
      iban: string
      branch: Branch | null
    },
  ) => request<ExpensePublic>('POST', '/platform/expenses', { token, json: payload }),
  decideExpense: (
    token: string,
    claimId: number,
    action: 'approve' | 'reject' | 'pay',
  ) =>
    request<ExpensePublic>('PATCH', `/platform/expenses/${claimId}/${action}`, {
      token,
    }),

  events: (token: string) =>
    request<EventPublic[]>('GET', '/platform/events', { token }),
  createEvent: (
    token: string,
    payload: { title: string; eventDate: string; branch: Branch | null },
  ) => request<EventPublic>('POST', '/platform/events', { token, json: payload }),
  checkin: (token: string, qrCode: string, userId: number) =>
    request<EventCheckinResult>('POST', '/platform/events/checkin', {
      token,
      json: { qrCode, userId },
    }),

  courses: (token: string) =>
    request<CoursePublic[]>('GET', '/platform/courses', { token }),
  createCourse: (
    token: string,
    payload: { title: string; description: string; branch: Branch | null },
  ) => request<CoursePublic>('POST', '/platform/courses', { token, json: payload }),
  completeCourse: (token: string, courseId: number) =>
    request<CourseCompleteResult>(
      'POST',
      `/platform/courses/${courseId}/complete`,
      { token },
    ),
  assignCourseRole: (
    token: string,
    courseId: number,
    userId: number,
    courseRole: 'INSTRUCTOR' | 'STUDENT',
  ) =>
    request<unknown>('POST', `/platform/courses/${courseId}/roles`, {
      token,
      json: { userId, courseRole },
    }),

  quizzes: (token: string) =>
    request<SpaceQuiz[]>('GET', '/platform/games/space-quiz', { token }),
  answerQuiz: (token: string, quizId: string, answer: string) =>
    request<SpaceQuizResult>('POST', '/platform/games/space-quiz', {
      token,
      json: { quizId, answer },
    }),

  news: (token: string) =>
    request<NewsPublic[]>('GET', '/platform/news', { token }),
  createNews: (token: string, payload: { title: string; body: string }) =>
    request<NewsPublic>('POST', '/platform/news', { token, json: payload }),
  setNewsStatus: (token: string, articleId: number, status: string) =>
    request<NewsPublic>('PATCH', `/platform/news/${articleId}/status`, {
      token,
      json: { status },
    }),

  pointsBalance: (token: string) =>
    request<PointsBalance>('GET', '/points/me/balance', { token }),
  points: (token: string, limit?: number) =>
    request<UserPointsResponse>('GET', '/points/me', { token, params: { limit } }),
}

/* ------------------------------------------------------------------ *
 * Admin
 * ------------------------------------------------------------------ */

export const admin = {
  users: (token: string) => request<UserPublic[]>('GET', '/admin/users', { token }),
  user: (token: string, userId: number) =>
    request<UserPublic>('GET', `/admin/users/${userId}`, { token }),
  auditLogs: (token: string, limit = 30) =>
    request<AuditLogPublic[]>('GET', '/admin/audit-logs', {
      token,
      params: { limit },
    }),
  assignRole: (token: string, userId: number, role: Role, branch: Branch | null) =>
    request<unknown>('POST', `/admin/users/${userId}/roles`, {
      token,
      json: { role, branch },
    }),
  removeRole: (token: string, userId: number, roleId: number) =>
    request<void>('DELETE', `/admin/users/${userId}/roles/${roleId}`, { token }),
}

/* ------------------------------------------------------------------ *
 * Chat
 * ------------------------------------------------------------------ */

export const chat = {
  send: (token: string, messages: ChatTurn[]) =>
    request<ChatResponse>('POST', '/chat', { token, json: { messages } }),
  status: (token: string) =>
    request<ChatStatusResponse>('GET', '/chat/status', { token }),
}
