/**
 * My documents.
 *
 * Four instrument cards — volunteer form, protection form, certificate, and
 * activity report — each showing the state of the volunteer's latest copy, the
 * template behind it, one-click PDF generation, download, and signed-scan
 * upload. The contract stays with the volunteer coordinator, so its card is a
 * read-only status plate — except that admins can replace its template.
 */

import { useMemo, useRef, useState } from 'react'
import {
  BadgeCheck,
  Download,
  ExternalLink,
  FileCheck,
  FileText,
  FileUp,
  Rows3,
  ShieldCheck,
  Upload,
  LoaderCircle,
} from 'lucide-react'

import {
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Notice,
  Panel,
  Pill,
  Spinner,
  Stat,
  cx,
} from '../components/ui'
import { documents, downloadFile, fetchObjectUrl } from '../lib/api'
import type {
  DocumentTemplatePublic,
  DocumentType,
  GeneratedDocumentPublic,
} from '../lib/types'
import { DOCUMENT_TYPES } from '../lib/types'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'
import { useResource, errorMessage } from '../lib/useResource'
import {
  docLabel,
  formatDate,
  formatNumber,
  statusLabel,
  statusTone,
} from '../lib/labels'
import { sceneChannels } from '../lib/scene-director'

const DOC_ICON: Record<DocumentType, typeof FileText> = {
  CONTRACT: FileText,
  FISA_VOLUNTARIAT: FileCheck,
  FISA_PROTECTIE: ShieldCheck,
  CERTIFICAT: BadgeCheck,
  RAPORT_ACTIVITATE: Rows3,
}

/** Documents a volunteer may issue for themselves. */
const SELF_SERVICE: ReadonlySet<DocumentType> = new Set<DocumentType>([
  'FISA_VOLUNTARIAT',
  'FISA_PROTECTIE',
  'CERTIFICAT',
  'RAPORT_ACTIVITATE',
])

export function MyDocumentsView() {
  const { t, lang } = useLang()
  const { token, user, isStaff, isAdmin } = useSession()
  const toast = useToast()

  const [busyType, setBusyType] = useState<DocumentType | null>(null)
  const [replacingTemplate, setReplacingTemplate] = useState(false)
  const [cardError, setCardError] = useState<Record<string, string>>({})
  const fileInputs = useRef<Record<number, HTMLInputElement | null>>({})
  const templateInputRef = useRef<HTMLInputElement | null>(null)

  const docsQuery = useResource<GeneratedDocumentPublic[]>(
    () => documents.list(token ?? ''),
    `my-docs:${token}:${isStaff}`,
  )

  const hoursQuery = useResource(
    () => documents.hours(token ?? '', user?.id ?? 0),
    `my-hours:${token}:${user?.id}`,
  )

  const templatesQuery = useResource<DocumentTemplatePublic[]>(
    () => documents.templates(token ?? ''),
    `templates:${token}`,
  )

  const docs = useMemo(() => docsQuery.data ?? [], [docsQuery.data])

  /** Latest document per type. */
  const latestByType = useMemo(() => {
    const map = new Map<DocumentType, GeneratedDocumentPublic>()
    for (const doc of docs) {
      const current = map.get(doc.docType)
      if (!current || doc.createdAt > current.createdAt) {
        map.set(doc.docType, doc)
      }
    }
    return map
  }, [docs])

  const activeTemplateByType = useMemo(() => {
    const map = new Map<DocumentType, DocumentTemplatePublic>()
    for (const template of templatesQuery.data ?? []) {
      if (template.isActive) map.set(template.docType, template)
    }
    return map
  }, [templatesQuery.data])

  if (!token || !user) return null

  const fire = (kind: 'generate' | 'download' | 'upload') => {
    sceneChannels.firePulse(kind)
  }

  const generate = async (docType: DocumentType) => {
    setBusyType(docType)
    setCardError((current) => ({ ...current, [docType]: '' }))
    try {
      const created = await documents.selfGenerate(token, {
        docType,
        includeAnnexes: docType === 'CERTIFICAT',
      })
      toast.success(
        t('generated_ok', {
          nums: created.map((doc) => doc.registryNumber).join(', '),
        }),
      )
      fire('generate')
      docsQuery.reload()
    } catch (error) {
      setCardError((current) => ({
        ...current,
        [docType]: errorMessage(error),
      }))
    } finally {
      setBusyType(null)
    }
  }

  const download = async (doc: GeneratedDocumentPublic) => {
    try {
      const safe = doc.registryNumber.replace(/\//g, '_')
      await downloadFile(
        doc.downloadUrl,
        token,
        `${safe}_${doc.docType.toLowerCase()}.pdf`,
      )
      fire('download')
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const previewTemplate = async (template: DocumentTemplatePublic) => {
    try {
      const url = await fetchObjectUrl(template.downloadUrl, token)
      window.open(url, '_blank', 'noopener')
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const uploadSigned = async (doc: GeneratedDocumentPublic, file: File) => {
    setBusyType(doc.docType)
    try {
      await documents.signedUpload(token, doc.id, file)
      toast.success(t('doc_card_signed_ok'))
      fire('upload')
      docsQuery.reload()
    } catch (error) {
      setCardError((current) => ({
        ...current,
        [doc.docType]: errorMessage(error),
      }))
    } finally {
      setBusyType(null)
    }
  }

  const totalHours = hoursQuery.data?.totalHours ?? 0

  const replaceContractTemplate = async (file: File) => {
    if (!token) return
    setCardError((current) => ({ ...current, CONTRACT: '' }))
    setReplacingTemplate(true)
    try {
      const created = await documents.uploadTemplate(token, 'CONTRACT', file, {})
      toast.success(t('upload_ok', { version: created.version }))
      fire('upload')
      templatesQuery.reload()
    } catch (error) {
      setCardError((current) => ({
        ...current,
        CONTRACT: errorMessage(error),
      }))
    } finally {
      setReplacingTemplate(false)
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[1.35rem] font-semibold tracking-[-0.02em] text-ink">
            {t('my_docs_title')}
          </h1>
          <p className="mt-1.5 max-w-[68ch] text-[0.84rem] leading-relaxed text-ink-2">
            {t('my_docs_caption')}
          </p>
        </div>
        <div className="flex gap-3">
          <Stat
            label={t('my_hours_metric')}
            value={formatNumber(totalHours, lang)}
            unit="h"
            tone="live"
          />
          <Stat
            label={t('roles')}
            value={user.roles.length}
            unit="/ 9"
            hint={docLabel('CONTRACT', lang)}
          />
        </div>
      </header>

      {docsQuery.error ? <ErrorNote message={docsQuery.error} /> : null}
      {docsQuery.loading && docs.length === 0 ? (
        <Spinner label={t('loading')} />
      ) : null}

      {isAdmin ? (
        <input
          ref={templateInputRef}
          type="file"
          accept="application/pdf"
          className="sr-only"
          onChange={(event) => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) void replaceContractTemplate(file)
          }}
        />
      ) : null}

      <ul className="grid gap-3 md:grid-cols-2">
        {DOCUMENT_TYPES.map((docType) => {
          const Icon = DOC_ICON[docType]
          const latest = latestByType.get(docType)
          const template = activeTemplateByType.get(docType)
          const selfService = SELF_SERVICE.has(docType)
          const error = cardError[docType]
          const busy = busyType === docType

          return (
            <Card as="li" key={docType} interactive className="flex flex-col">
              <div className="flex items-start justify-between gap-3 border-b border-white/8 px-4 py-3.5">
                <div className="flex min-w-0 items-center gap-3">
                  <span
                    className={cx(
                      'grid size-9 shrink-0 place-items-center rounded-[10px] border',
                      latest
                        ? 'border-orb/30 bg-orb/[0.08] text-orb'
                        : 'border-white/10 bg-white/[0.03] text-ink-3',
                    )}
                  >
                    <Icon className="size-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <h2 className="truncate text-[0.88rem] font-medium text-ink">
                      {docLabel(docType, lang)}
                    </h2>
                    <p className="mt-0.5 font-mono text-[0.58rem] tracking-[0.12em] text-ink-3 uppercase">
                      {docType}
                    </p>
                  </div>
                </div>
                {latest ? (
                  <Pill tone={statusTone(latest.status)}>
                    {statusLabel(latest.status, lang)}
                  </Pill>
                ) : (
                  <Pill tone="idle">{t('doc_card_missing')}</Pill>
                )}
              </div>

              <div className="flex flex-1 flex-col gap-3 px-4 py-3.5">
                <dl className="grid grid-cols-2 gap-x-3 gap-y-2.5">
                  <div>
                    <dt className="telemetry">{t('doc_card_latest')}</dt>
                    <dd className="mt-1 truncate font-mono text-[0.76rem] tabular-nums text-ink">
                      {latest ? latest.registryNumber : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="telemetry">{t('activity_date')}</dt>
                    <dd className="mt-1 truncate font-mono text-[0.76rem] text-ink-2">
                      {latest ? formatDate(latest.createdAt, lang) : '—'}
                    </dd>
                  </div>
                </dl>

                {!latest && !selfService ? (
                  <Notice>{t('doc_card_contract_locked')}</Notice>
                ) : null}

                {!latest && selfService ? (
                  <p className="text-[0.76rem] leading-snug text-ink-3">
                    {t('doc_card_none_yet')}
                  </p>
                ) : null}

                {error ? <ErrorNote message={error} /> : null}

                <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
                  {selfService ? (
                    <Button
                      size="sm"
                      variant="primary"
                      loading={busy}
                      disabled={busy}
                      icon={
                        busy ? undefined : (
                          <FileText className="size-3.5" aria-hidden="true" />
                        )
                      }
                      onClick={() => void generate(docType)}
                    >
                      {t('doc_card_generate')}
                    </Button>
                  ) : null}

                  {latest ? (
                    <>
                      <Button
                        size="sm"
                        variant="secondary"
                        icon={<Download className="size-3.5" aria-hidden="true" />}
                        onClick={() => void download(latest)}
                      >
                        {t('download_pdf')}
                      </Button>

                      <input
                        ref={(node) => {
                          fileInputs.current[latest.id] = node
                        }}
                        type="file"
                        accept="application/pdf"
                        className="sr-only"
                        onChange={(event) => {
                          const file = event.target.files?.[0]
                          event.target.value = ''
                          if (file) void uploadSigned(latest, file)
                        }}
                      />
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy || latest.status === 'SIGNED'}
                        icon={<Upload className="size-3.5" aria-hidden="true" />}
                        onClick={() => fileInputs.current[latest.id]?.click()}
                      >
                        {t('doc_card_upload_signed')}
                      </Button>
                    </>
                  ) : null}

                  {docType === 'CONTRACT' && isAdmin ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={replacingTemplate}
                      disabled={replacingTemplate}
                      icon={<FileUp className="size-3.5" aria-hidden="true" />}
                      onClick={() => templateInputRef.current?.click()}
                    >
                      {t('doc_card_replace_template')}
                    </Button>
                  ) : null}

                  {template ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={
                        <ExternalLink className="size-3.5" aria-hidden="true" />
                      }
                      onClick={() => void previewTemplate(template)}
                    >
                      {t('doc_card_preview_template')}
                    </Button>
                  ) : null}
                </div>
              </div>
            </Card>
          )
        })}
      </ul>

      <Panel
        title={t('search_and_registry')}
        description={t('my_docs_caption')}
        actions={
          <Button
            size="sm"
            variant="ghost"
            loading={docsQuery.loading}
            icon={<LoaderCircle className="size-3.5" aria-hidden="true" />}
            onClick={docsQuery.reload}
          >
            {t('retry')}
          </Button>
        }
      >
        {docs.length === 0 && !docsQuery.loading ? (
          <EmptyState
            title={t('no_docs')}
            body={t('doc_card_contract_locked')}
            icon={<FileText className="size-5" aria-hidden="true" />}
          />
        ) : (
          <ul className="flex flex-col gap-2">
            {docs.map((doc) => (
              <li
                key={doc.id}
                className="flex flex-wrap items-center gap-3 rounded-[12px] border border-white/8 bg-white/[0.02] px-3.5 py-3"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[0.84rem] text-ink">
                    {docLabel(doc.docType, lang)}
                  </p>
                  <p className="mt-0.5 truncate font-mono text-[0.62rem] text-ink-3">
                    {doc.registryNumber} · v{doc.templateVersion} ·{' '}
                    {formatDate(doc.createdAt, lang)} ·{' '}
                    {doc.sha256Hash.slice(0, 12)}…
                  </p>
                </div>
                <Pill tone={statusTone(doc.status)}>
                  {statusLabel(doc.status, lang)}
                </Pill>
                <Button
                  size="sm"
                  variant="secondary"
                  icon={<Download className="size-3.5" aria-hidden="true" />}
                  onClick={() => void download(doc)}
                >
                  {t('download_pdf')}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  )
}
