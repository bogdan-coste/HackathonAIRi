/**
 * TypeScript mirrors of the FastAPI schemas in
 * `src/hackathon/api/models/schemas.py`.
 *
 * Field names are copied verbatim, including the places where the backend
 * mixes snake_case (`access_token`, `is_minor`) with camelCase (`docType`).
 * Do not "tidy" them: they are the wire format.
 */

export const BRANCHES = [
  'BUCURESTI',
  'CLUJ_NAPOCA',
  'TIMISOARA',
  'PITESTI',
  'BUZAU',
] as const
export type Branch = (typeof BRANCHES)[number]

export const ROLES = [
  'ADMIN',
  'COORDONATOR_FILIALA',
  'RESPONSABIL_VOLUNTARI',
  'FINANCIAR',
  'EDITOR_CURS',
  'EDITOR_STIRI',
  'STAFF_EVENIMENT',
  'VOLUNTAR',
  'PARTICIPANT',
] as const
export type Role = (typeof ROLES)[number]

export const DOCUMENT_TYPES = [
  'CONTRACT',
  'FISA_VOLUNTARIAT',
  'FISA_PROTECTIE',
  'CERTIFICAT',
  'RAPORT_ACTIVITATE',
] as const
export type DocumentType = (typeof DOCUMENT_TYPES)[number]

export const CONTRACT_STATUSES = [
  'DRAFT',
  'GENERATED',
  'SIGNED',
  'ACTIVE',
  'ENDED',
] as const
export type ContractStatus = (typeof CONTRACT_STATUSES)[number]

export const NEWS_STATUSES = ['DRAFT', 'REVIEW', 'PUBLISHED'] as const
export type NewsStatus = (typeof NEWS_STATUSES)[number]

export const EXPENSE_STATUSES = [
  'SUBMITTED',
  'APPROVED',
  'PAID',
  'REJECTED',
] as const
export type ExpenseStatus = (typeof EXPENSE_STATUSES)[number]

/** Roles that unlock the volunteer-management panel. */
export const STAFF_ROLES: ReadonlySet<Role> = new Set<Role>([
  'ADMIN',
  'RESPONSABIL_VOLUNTARI',
  'COORDONATOR_FILIALA',
])

export interface UserRolePublic {
  id: number
  role: Role
  branch: Branch | null
}

export interface UserPublic {
  id: number
  email: string
  name: string
  birthDate: string | null
  branch: Branch | null
  roles: UserRolePublic[]
  createdAt: string
  username: string
  phone: string
  cnp: string
  id_document_series: string
  id_document_number: string
  address: string
  is_minor: boolean
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_at: string
  user: UserPublic
}

export interface DemoUserPublic {
  id: number
  email: string
  name: string
  username: string
  branch: Branch | null
  roles: UserRolePublic[]
  is_minor: boolean
}

export interface GeneratedDocumentPublic {
  id: number
  userId: number
  userName: string
  templateId: number
  templateVersion: number
  docType: DocumentType
  registryYear: number
  registrySequence: number
  registryNumber: string
  contractDocumentId: number | null
  sha256Hash: string
  status: ContractStatus
  createdBy: number | null
  createdAt: string
  downloadUrl: string
}

export interface DocumentSearchResult extends GeneratedDocumentPublic {
  rank: number
  snippet: string
}

export interface DocumentTemplatePublic {
  id: number
  docType: DocumentType
  version: number
  title: string
  description: string
  sha256Hash: string
  isCustomUpload: boolean
  isActive: boolean
  uploadedBy: number | null
  createdAt: string
  downloadUrl: string
}

export interface VolunteerHoursPublic {
  id: number
  userId: number
  activityDate: string
  hours: number
  activityDescription: string
  responsibilities: string
  competenciesAcquired: string
  evaluation: string
  loggedBy: number | null
  createdAt: string
}

export interface VolunteerHoursSummary {
  userId: number
  totalHours: number
  entries: VolunteerHoursPublic[]
}

export interface ParentalConsentPublic {
  userId: number
  parentName: string
  parentCnp: string
  parentContact: string
  consentGiven: boolean
  consentAt: string | null
  recordedBy: number | null
}

export interface PolicySettingPublic {
  key: string
  value: string
  updatedBy: number | null
  updatedAt: string
}

export interface EventPublic {
  id: number
  title: string
  eventDate: string
  branch: Branch | null
  qrCode: string
  checkinsCount: number
  createdAt: string
}

export interface EventCheckinResult {
  pointsAwarded: boolean
  checkinsCount?: number
}

export interface CourseRoleEntry {
  userId: number
  userName: string
  courseRole: 'INSTRUCTOR' | 'STUDENT'
}

export interface CoursePublic {
  id: number
  title: string
  description: string
  branch: Branch | null
  createdBy: number | null
  createdAt: string
  roles: CourseRoleEntry[]
}

export interface CourseCompleteResult {
  created?: boolean
  pointsAwarded?: boolean
}

export interface NewsPublic {
  id: number
  title: string
  body: string
  status: NewsStatus
  authorId: number | null
  authorName: string | null
  reviewedBy: number | null
  publishedAt: string | null
  createdAt: string
}

export interface ExpensePublic {
  id: number
  userId: number
  userName: string
  branch: Branch | null
  amount: number
  description: string
  iban: string
  status: ExpenseStatus
  approvedBy: number | null
  paidBy: number | null
  createdAt: string
}

export interface PointTransactionPublic {
  id: number
  userId: number
  points: number
  reason: string
  source: string
  sourceId: string
  idempotencyKey: string
  createdAt: string
}

export interface UserPointsResponse {
  userId: number
  balance: number
  transactions: PointTransactionPublic[]
}

export interface PointsBalance {
  userId?: number
  balance: number
}

export interface AuditLogPublic {
  id: number
  actorId: number | null
  action: string
  entity: string
  entityId: string
  details: Record<string, unknown>
  createdAt: string
}

export interface MetaConfigResponse {
  branches: Branch[]
  roles: Role[]
  minimum_signup_age: number
  demo_mode: boolean
}

export type QuizId = 'rospin-sat-1' | 'orbita-leo' | 'legea-78'

export interface SpaceQuiz {
  quizId: QuizId
  question: string
  points: number
}

export interface SpaceQuizResult {
  correct: boolean
  pointsAwarded: boolean
  message?: string
  transaction?: PointTransactionPublic
}

export interface ChatTurn {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatResponse {
  reply: string
  provider: string | null
}

export interface ChatStatusResponse {
  provider: string | null
  mode: 'llm' | 'fallback'
}

export interface OnboardingLinkPublic {
  token: string
  branch: Branch | null
  createdAt: string
  used: boolean
}

/** Body of `POST /auth/signup` — snake_case on the wire. */
export interface SignupRequest {
  full_name: string
  cnp: string
  id_document_series: string
  id_document_number: string
  address: string
  date_of_birth: string
  branch: Branch | null
  email: string
  phone: string
  username: string
  password: string
  parent_name?: string | null
  parent_cnp?: string | null
  parent_contact?: string | null
  parent_consent_given?: boolean
}

/** Body of `POST /documents/volunteers` and the public onboarding link. */
export type VolunteerCreateRequest = Omit<SignupRequest, 'username' | 'password'>

export interface GenerateDocumentRequest {
  docType: DocumentType
  userId?: number | null
  includeAnnexes?: boolean
  allowDuplicate?: boolean
  activitiesSummary?: string | null
  competencies?: string | null
  coordinatorName?: string | null
}
