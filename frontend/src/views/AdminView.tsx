/**
 * Admin — layout, policies, roles & audit.
 *
 * Parity with the old Streamlit admin panel:
 *
 *   1. replace a PDF layout (versioned, active/archived),
 *   2. the catalogue of the five legal document types,
 *   3. configurable policy settings,
 *   4. role administration (role + branch scope),
 *   5. the audit trail.
 *
 * Every string comes from `../lib/i18n`; every surface from the kit.
 */

import { useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'

import {
  Activity,
  CircleCheckBig,
  CircleDashed,
  Eye,
  FileUp,
  Layers,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Trash,
  Users,
} from 'lucide-react'

import { admin as adminApi, documents, fetchObjectUrl } from '../lib/api'
import { branchLabel, docLabel, formatDateTime, roleLabel } from '../lib/labels'
import { BRANCHES, DOCUMENT_TYPES, ROLES } from '../lib/types'
import type {
  AuditLogPublic,
  Branch,
  DocumentTemplatePublic,
  DocumentType,
  PolicySettingPublic,
  Role,
  UserPublic,
  UserRolePublic,
} from '../lib/types'
import { errorMessage, useAction, useResource } from '../lib/useResource'
import { sceneChannels } from '../lib/scene-director'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'
import {
  Button,
  Checkbox,
  ErrorNote,
  Field,
  Panel,
  Pill,
  Select,
  Spinner,
  TextInput,
} from '../components/ui'

/* ------------------------------------------------------------------ *
 * Narrowing helpers — the wire is stringly typed on the form side.
 * ------------------------------------------------------------------ */

const ROLE_VALUES: ReadonlySet<string> = new Set<string>(ROLES)
const BRANCH_VALUES: ReadonlySet<string> = new Set<string>(BRANCHES)
const DOCUMENT_TYPE_VALUES: ReadonlySet<string> = new Set<string>(DOCUMENT_TYPES)

function isRole(value: string): value is Role {
  return ROLE_VALUES.has(value)
}

function isBranch(value: string): value is Branch {
  return BRANCH_VALUES.has(value)
}

function isDocumentType(value: string): value is DocumentType {
  return DOCUMENT_TYPE_VALUES.has(value)
}

const FILE_INPUT_ID = 'admin-template-file'

/** Panel headings carry a Lucide glyph so the page reads as instruments. */
function PanelTitle({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="text-ink-3" aria-hidden="true">
        {icon}
      </span>
      {children}
    </span>
  )
}

/* ------------------------------------------------------------------ *
 * Policy row — one setting, one draft, one write.
 * ------------------------------------------------------------------ */

function PolicyRow({
  setting,
  token,
  onSaved,
}: {
  setting: PolicySettingPublic
  token: string
  onSaved: () => void
}) {
  const { lang, t } = useLang()
  const toast = useToast()
  const { run, pending, error } = useAction()
  // The parent remounts this row (via key) whenever the stored value changes,
  // so the draft below always starts from what the server last confirmed.
  const [draft, setDraft] = useState(setting.value)

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const saved = await run(() =>
      documents.updateSetting(token, setting.key, draft),
    )
    if (!saved) return
    toast.success(t('policy_ok', { key: setting.key }))
    onSaved()
  }

  return (
    <li className="rounded-[14px] border border-white/8 bg-white/[0.02] p-3.5">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => void handleSave(event)}
      >
        <div className="min-w-0 flex-1 basis-[min(24rem,100%)]">
          <TextInput
            label={
              <span className="font-mono text-[0.7rem] tracking-[0.06em] text-ink-2">
                {setting.key}
              </span>
            }
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            autoComplete="off"
            spellCheck={false}
          />
        </div>
        <Button
          type="submit"
          variant="primary"
          loading={pending}
          disabled={draft === setting.value}
        >
          {t('policy_save_btn')}
        </Button>
      </form>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <span className="telemetry">
          {formatDateTime(setting.updatedAt, lang)}
        </span>
        {error ? <ErrorNote message={error} /> : null}
      </div>
    </li>
  )
}

/* ------------------------------------------------------------------ *
 * Assigned role row — remove one grant.
 * ------------------------------------------------------------------ */

function UserRoleRow({
  entry,
  token,
  userId,
  onRemoved,
}: {
  entry: UserRolePublic
  token: string
  userId: number
  onRemoved: () => void
}) {
  const { lang, t } = useLang()
  const { run, pending, error } = useAction()

  async function handleRemove() {
    const removed = await run(async () => {
      await adminApi.removeRole(token, userId, entry.id)
      return true
    })
    if (!removed) return
    onRemoved()
  }

  return (
    <li className="rounded-[14px] border border-white/8 bg-white/[0.02] px-3.5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="text-[0.84rem] font-medium text-ink">
            {roleLabel(entry.role, lang)}
          </span>
          <Pill tone="idle">{entry.role}</Pill>
          <Pill tone={entry.branch ? 'live' : 'idle'}>
            {branchLabel(entry.branch)}
          </Pill>
        </div>
        <Button
          variant="danger"
          size="sm"
          icon={<Trash className="size-3.5" aria-hidden="true" />}
          loading={pending}
          onClick={() => void handleRemove()}
        >
          {t('admin_remove_role')}
        </Button>
      </div>
      {error ? (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      ) : null}
    </li>
  )
}

/* ------------------------------------------------------------------ *
 * The view
 * ------------------------------------------------------------------ */

export function AdminView() {
  const { token } = useSession()
  const { lang, t } = useLang()
  const toast = useToast()

  /* Upload form */
  const fileRef = useRef<HTMLInputElement>(null)
  const [docType, setDocType] = useState<DocumentType>('CONTRACT')
  const [uploadTitle, setUploadTitle] = useState('')
  const [uploadDescription, setUploadDescription] = useState('')
  const [fileName, setFileName] = useState('')
  const upload = useAction()

  /* Roles form */
  const [selectedUserId, setSelectedUserId] = useState<number | null>(null)
  const [role, setRole] = useState<Role>('VOLUNTAR')
  const [branch, setBranch] = useState<Branch | null>(null)
  const assign = useAction()

  /* Catalogue + preview */
  const [showHistory, setShowHistory] = useState(false)
  const [previewingId, setPreviewingId] = useState<number | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)

  const templates = useResource<DocumentTemplatePublic[]>(
    () =>
      token
        ? documents.templates(token, showHistory)
        : Promise.resolve<DocumentTemplatePublic[]>([]),
    `admin:templates:${showHistory ? 'history' : 'active'}:${token ?? 'anon'}`,
  )
  const settings = useResource<PolicySettingPublic[]>(
    () =>
      token
        ? documents.settings(token)
        : Promise.resolve<PolicySettingPublic[]>([]),
    `admin:settings:${token ?? 'anon'}`,
  )
  const users = useResource<UserPublic[]>(
    () => (token ? adminApi.users(token) : Promise.resolve<UserPublic[]>([])),
    `admin:users:${token ?? 'anon'}`,
  )
  const audit = useResource<AuditLogPublic[]>(
    () =>
      token
        ? adminApi.auditLogs(token, 30)
        : Promise.resolve<AuditLogPublic[]>([]),
    `admin:audit:${token ?? 'anon'}`,
  )

  const templateList = templates.data ?? []
  const settingList = settings.data ?? []
  const userList = users.data ?? []
  const auditRows = (audit.data ?? []).slice(0, 15)

  const grouped = new Map<DocumentType, DocumentTemplatePublic[]>()
  for (const item of templateList) {
    const bucket = grouped.get(item.docType)
    if (bucket) bucket.push(item)
    else grouped.set(item.docType, [item])
  }
  // A type is "defined" once at least one layout is registered for it.
  const definedCount = DOCUMENT_TYPES.filter(
    (type) => (grouped.get(type) ?? []).length > 0,
  ).length

  const selectedUser =
    userList.find((user) => user.id === selectedUserId) ?? userList[0] ?? null

  const userOptions = userList.map((user) => ({
    value: String(user.id),
    label: `${user.name} · ${user.email}`,
  }))
  const roleOptions = ROLES.map((value) => ({
    value,
    label: roleLabel(value, lang),
  }))
  const branchOptions = [
    { value: '', label: t('branch_all') },
    ...BRANCHES.map((value) => ({ value, label: branchLabel(value) })),
  ]

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const file = fileRef.current?.files?.[0]
    if (!file || !token) return

    const created = await upload.run(() =>
      documents.uploadTemplate(token, docType, file, {
        title: uploadTitle.trim() ? uploadTitle.trim() : undefined,
        description: uploadDescription.trim()
          ? uploadDescription.trim()
          : undefined,
      }),
    )
    if (!created) return

    toast.success(t('upload_ok', { version: created.version }))
    sceneChannels.firePulse('upload')
    if (fileRef.current) fileRef.current.value = ''
    setFileName('')
    setUploadTitle('')
    setUploadDescription('')
    templates.reload()
  }

  function startReplace(type: DocumentType) {
    setDocType(type)
    document
      .getElementById('admin-upload')
      ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    fileRef.current?.click()
  }

  async function previewTemplate(template: DocumentTemplatePublic) {
    if (!token) return
    setPreviewingId(template.id)
    setPreviewError(null)
    try {
      // `downloadUrl` is a protected server path: it needs the bearer token.
      const objectUrl = await fetchObjectUrl(template.downloadUrl, token)
      window.open(objectUrl, '_blank', 'noopener')
      sceneChannels.firePulse('download')
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 30_000)
    } catch (caught) {
      setPreviewError(errorMessage(caught))
    } finally {
      setPreviewingId(null)
    }
  }

  async function handleAssign() {
    if (!token || !selectedUser) return
    const assigned = await assign.run(async () => {
      await adminApi.assignRole(token, selectedUser.id, role, branch)
      return true
    })
    if (!assigned) return
    toast.success(t('admin_role_assigned', { role: roleLabel(role, lang) }))
    users.reload()
  }

  return (
    <div className="flex w-full flex-col gap-5">
      {/* ---------------------------------------------------------- *
       * Header
       * ---------------------------------------------------------- */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-white/8 pb-5">
        <div className="min-w-0">
          <h1 className="text-[1.55rem] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[1.75rem]">
            {t('admin_title')}
          </h1>
          <p className="mt-2 max-w-[74ch] text-[0.85rem] leading-relaxed text-ink-2">
            {t('admin_caption')}
          </p>
        </div>
        <Pill tone="live" dot className="shrink-0">
          <ShieldCheck className="size-3" aria-hidden="true" />
          {t('nav_admin')}
        </Pill>
      </header>

      {/* ---------------------------------------------------------- *
       * 1 · Upload a new layout
       * ---------------------------------------------------------- */}
      <Panel
        id="admin-upload"
        title={<PanelTitle icon={<FileUp className="size-4" />}>{t('upload_header')}</PanelTitle>}
      >
        <form className="grid gap-3.5 sm:grid-cols-2" onSubmit={(event) => void handleUpload(event)}>
          <Select
            label={t('upload_doc_type')}
            options={DOCUMENT_TYPES.map((value) => ({
              value,
              label: docLabel(value, lang),
            }))}
            value={docType}
            onChange={(event) => {
              const next = event.target.value
              if (isDocumentType(next)) setDocType(next)
            }}
          />
          <TextInput
            label={t('upload_title_opt')}
            value={uploadTitle}
            onChange={(event) => setUploadTitle(event.target.value)}
            autoComplete="off"
          />
          <TextInput
            label={t('upload_desc_opt')}
            value={uploadDescription}
            onChange={(event) => setUploadDescription(event.target.value)}
            autoComplete="off"
          />
          <Field
            label={t('upload_file')}
            htmlFor={FILE_INPUT_ID}
            hint={
              fileName ? (
                <span className="font-mono text-[0.7rem]">{fileName}</span>
              ) : undefined
            }
          >
            <input
              ref={fileRef}
              id={FILE_INPUT_ID}
              type="file"
              accept="application/pdf"
              onChange={(event) =>
                setFileName(event.target.files?.[0]?.name ?? '')
              }
              className="w-full cursor-pointer rounded-[10px] border border-white/10 bg-white/[0.03] px-3 py-2.5 text-[0.78rem] text-ink-2 transition-colors hover:border-white/16 focus:border-orb/50 focus:outline-none file:mr-3 file:cursor-pointer file:rounded-[7px] file:border-0 file:bg-white/10 file:px-2.5 file:py-1.5 file:font-mono file:text-[0.62rem] file:tracking-[0.14em] file:uppercase file:text-ink"
            />
          </Field>
          <div className="flex flex-wrap items-center justify-end gap-3 sm:col-span-2">
            <Button
              type="submit"
              variant="primary"
              icon={<FileUp className="size-4" aria-hidden="true" />}
              loading={upload.pending}
              disabled={!fileName}
            >
              {t('upload_btn')}
            </Button>
          </div>
          {upload.error ? (
            <div className="sm:col-span-2">
              <ErrorNote message={upload.error} />
            </div>
          ) : null}
        </form>
      </Panel>

      {/* ---------------------------------------------------------- *
       * 2 · Template catalogue
       * ---------------------------------------------------------- */}
      <Panel
        id="admin-templates"
        title={<PanelTitle icon={<Layers className="size-4" />}>{t('tpl_catalogue')}</PanelTitle>}
      >
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p
              className="font-mono text-[0.72rem] tracking-[0.08em] text-ink-3 tabular-nums"
              aria-live="polite"
            >
              {t('tpl_summary', {
                defined: definedCount,
                total: DOCUMENT_TYPES.length,
              })}
            </p>
            <Checkbox
              label={t('show_history')}
              checked={showHistory}
              onChange={(event) => setShowHistory(event.target.checked)}
            />
          </div>

          {previewError ? <ErrorNote message={previewError} /> : null}

          {templates.loading ? (
            <Spinner label={t('loading')} />
          ) : templates.error ? (
            <ErrorNote message={templates.error} />
          ) : (
            <ul className="flex flex-col gap-2.5">
              {DOCUMENT_TYPES.map((type) => {
                const rows = [...(grouped.get(type) ?? [])].sort(
                  (a, b) => b.version - a.version,
                )
                const latest = rows[0]
                return (
                  <li
                    key={type}
                    className="overflow-hidden rounded-[14px] border border-white/8 bg-white/[0.02]"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-white/8 px-4 py-2.5">
                      <div className="flex min-w-0 items-center gap-2.5">
                        {rows.length > 0 ? (
                          <CircleCheckBig
                            className="size-4 shrink-0 text-orb"
                            aria-hidden="true"
                          />
                        ) : (
                          <CircleDashed
                            className="size-4 shrink-0 text-ink-3"
                            aria-hidden="true"
                          />
                        )}
                        <span className="truncate text-[0.88rem] font-medium text-ink">
                          {docLabel(type, lang)}
                        </span>
                        <span className="font-mono text-[0.6rem] tracking-[0.14em] text-ink-3">
                          {type}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {latest ? (
                          <Pill tone={latest.isActive ? 'live' : 'idle'}>
                            v{latest.version}
                          </Pill>
                        ) : (
                          <Pill tone="idle">{t('tpl_missing_state')}</Pill>
                        )}
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<FileUp className="size-3.5" aria-hidden="true" />}
                          aria-controls="admin-upload"
                          onClick={() => startReplace(type)}
                        >
                          {t('replace_tpl')}
                        </Button>
                      </div>
                    </div>

                    {rows.length === 0 ? (
                      <p className="px-4 py-3 text-[0.78rem] leading-relaxed text-ink-3">
                        {t('tpl_missing_hint')}
                      </p>
                    ) : (
                      <ul className="divide-y divide-white/8">
                        {rows.map((template) => (
                          <li
                            key={template.id}
                            className="flex flex-wrap items-start justify-between gap-3 px-4 py-3"
                          >
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-[0.84rem] font-medium text-ink">
                                  {template.title}
                                </span>
                                <span className="font-mono text-[0.7rem] text-orb tabular-nums">
                                  v{template.version}
                                </span>
                                <Pill tone={template.isActive ? 'ok' : 'idle'}>
                                  {template.isActive
                                    ? t('status_ACTIVE')
                                    : t('status_ENDED')}
                                </Pill>
                                <Pill
                                  tone={template.isCustomUpload ? 'solar' : 'idle'}
                                >
                                  {template.isCustomUpload
                                    ? t('tpl_custom')
                                    : t('tpl_bundled')}
                                </Pill>
                              </div>
                              {template.description ? (
                                <p className="mt-1.5 max-w-[80ch] text-[0.78rem] leading-relaxed text-ink-2">
                                  {template.description}
                                </p>
                              ) : null}
                              <p className="mt-1.5 font-mono text-[0.64rem] tracking-[0.06em] text-ink-3">
                                {formatDateTime(template.createdAt, lang)} ·{' '}
                                sha256:{template.sha256Hash.slice(0, 12)}
                              </p>
                            </div>
                            <Button
                              size="sm"
                              icon={<Eye className="size-3.5" aria-hidden="true" />}
                              loading={previewingId === template.id}
                              onClick={() => void previewTemplate(template)}
                            >
                              {t('preview_tpl')}
                            </Button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      </Panel>

      {/* ---------------------------------------------------------- *
       * 3 · Policy settings
       * ---------------------------------------------------------- */}
      <Panel
        id="admin-policies"
        title={
          <PanelTitle icon={<SlidersHorizontal className="size-4" />}>
            {t('policies_header')}
          </PanelTitle>
        }
      >
        {settings.loading ? (
          <Spinner label={t('loading')} />
        ) : settings.error ? (
          <ErrorNote message={settings.error} />
        ) : (
          <ul className="flex flex-col gap-2.5">
            {settingList.map((setting) => (
              <PolicyRow
                key={`${setting.key}:${setting.value}`}
                setting={setting}
                token={token ?? ''}
                onSaved={settings.reload}
              />
            ))}
          </ul>
        )}
      </Panel>

      {/* ---------------------------------------------------------- *
       * 4 · Role administration
       * ---------------------------------------------------------- */}
      <Panel
        id="admin-roles"
        title={
          <PanelTitle icon={<Users className="size-4" />}>
            {t('admin_roles_header')}
          </PanelTitle>
        }
      >
        {users.loading ? (
          <Spinner label={t('loading')} />
        ) : users.error ? (
          <ErrorNote message={users.error} />
        ) : (
          <div className="flex flex-col gap-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)_auto] lg:items-end">
              <Select
                label={t('admin_select_user')}
                options={userOptions}
                value={selectedUser ? String(selectedUser.id) : ''}
                onChange={(event) => {
                  const next = Number(event.target.value)
                  setSelectedUserId(Number.isNaN(next) ? null : next)
                }}
              />
              <Select
                label={t('roles')}
                options={roleOptions}
                value={role}
                onChange={(event) => {
                  const next = event.target.value
                  if (isRole(next)) setRole(next)
                }}
              />
              <Select
                label={t('branch')}
                options={branchOptions}
                value={branch ?? ''}
                onChange={(event) => {
                  const next = event.target.value
                  setBranch(isBranch(next) ? next : null)
                }}
              />
              <Button
                variant="primary"
                icon={<Plus className="size-4" aria-hidden="true" />}
                loading={assign.pending}
                disabled={!selectedUser}
                onClick={() => void handleAssign()}
              >
                {t('admin_assign_role')}
              </Button>
            </div>

            {assign.error ? <ErrorNote message={assign.error} /> : null}

            <div>
              <div className="flex items-center justify-between gap-3">
                <span className="telemetry">{t('roles')}</span>
                <span className="font-mono text-[0.72rem] text-ink-3 tabular-nums">
                  {selectedUser ? selectedUser.roles.length : 0}
                </span>
              </div>
              <ul className="mt-2 flex flex-col gap-2" aria-live="polite">
                {selectedUser && token
                  ? selectedUser.roles.map((entry) => (
                      <UserRoleRow
                        key={entry.id}
                        entry={entry}
                        token={token}
                        userId={selectedUser.id}
                        onRemoved={users.reload}
                      />
                    ))
                  : null}
              </ul>
            </div>
          </div>
        )}
      </Panel>

      {/* ---------------------------------------------------------- *
       * 5 · Audit log
       * ---------------------------------------------------------- */}
      <Panel
        id="admin-audit"
        title={
          <PanelTitle icon={<Activity className="size-4" />}>
            {t('admin_audit_header')}
          </PanelTitle>
        }
        actions={
          <Pill tone="idle" className="tabular-nums">
            {auditRows.length}
          </Pill>
        }
      >
        {audit.loading ? (
          <Spinner label={t('loading')} />
        ) : audit.error ? (
          <ErrorNote message={audit.error} />
        ) : (
          <ol
            className="flex flex-col divide-y divide-white/8 overflow-hidden rounded-[14px] border border-white/8 bg-white/[0.02] font-mono text-[0.72rem] tabular-nums"
            aria-live="polite"
          >
            {auditRows.map((log) => (
              <li
                key={log.id}
                className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-3.5 py-2"
              >
                <span className="text-ink-3">
                  {formatDateTime(log.createdAt, lang)}
                </span>
                <span className="text-orb">{log.action}</span>
                <span className="text-ink">
                  {log.entity}#{log.entityId}
                </span>
                <span className="text-ink-3">actor={log.actorId ?? '—'}</span>
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </div>
  )
}
