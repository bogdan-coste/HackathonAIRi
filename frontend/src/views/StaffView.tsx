/**
 * Staff panel — volunteer management, document generation, hours, parental
 * consent, and the full-text registry search.
 *
 * Mirrors `hackathon/ui/views/staff_volunteers.py` and the document-list
 * component, with the same role gates the backend enforces.
 */

import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Check,
  Download,
  FileText,
  Hourglass,
  Plus,
  Search,
  ShieldCheck,
  Upload,
} from 'lucide-react'

import {
  Button,
  Checkbox,
  EmptyState,
  ErrorNote,
  Notice,
  Panel,
  Pill,
  Select,
  Spinner,
  TextArea,
  TextInput,
  cx,
} from '../components/ui'
import {
  documents,
  downloadFile,
  fetchObjectUrl,
} from '../lib/api'
import type {
  Branch,
  ContractStatus,
  DocumentSearchResult,
  DocumentType,
  GeneratedDocumentPublic,
  UserPublic,
  VolunteerHoursSummary,
} from '../lib/types'
import { BRANCHES, CONTRACT_STATUSES, DOCUMENT_TYPES } from '../lib/types'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'
import { errorMessage, useResource } from '../lib/useResource'
import {
  branchLabel,
  docLabel,
  formatDate,
  formatNumber,
  statusLabel,
  statusTone,
  todayIso,
} from '../lib/labels'
import { sceneChannels } from '../lib/scene-director'

const VOLUNTEER_PAGE_SIZE = 20
const REGISTRY_PAGE_SIZE = 10

function useDebounced<T>(value: T, delay = 320): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const handle = window.setTimeout(() => setDebounced(value), delay)
    return () => window.clearTimeout(handle)
  }, [value, delay])
  return debounced
}

export function StaffView() {
  const { t, lang } = useLang()
  const { token, user } = useSession()
  const toast = useToast()

  const [volunteerQuery, setVolunteerQuery] = useState('')
  const [volunteerLimit, setVolunteerLimit] = useState(VOLUNTEER_PAGE_SIZE)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [registryQuery, setRegistryQuery] = useState('')
  const [registryVisible, setRegistryVisible] = useState(REGISTRY_PAGE_SIZE)
  const [showAdd, setShowAdd] = useState(false)

  const volunteerScrollRef = useRef<HTMLDivElement>(null)
  const volunteerSentinelRef = useRef<HTMLDivElement>(null)
  const registryScrollRef = useRef<HTMLDivElement>(null)
  const registrySentinelRef = useRef<HTMLDivElement>(null)

  const debouncedVolunteer = useDebounced(volunteerQuery)
  const debouncedRegistry = useDebounced(registryQuery, 420)

  const volunteerList = useResource<UserPublic[]>(
    () =>
      documents.volunteers(token ?? '', {
        q: debouncedVolunteer || undefined,
        limit: volunteerLimit,
        offset: 0,
      }),
    `volunteers:${token}:${debouncedVolunteer}:${volunteerLimit}`,
  )

  const coordinators = useResource<UserPublic[]>(
    () => documents.coordinators(token ?? '', { limit: 50, offset: 0 }),
    `coordinators:${token}`,
  )

  const volunteers = useMemo(() => volunteerList.data ?? [], [volunteerList.data])
  const hasMoreVolunteers = volunteers.length >= volunteerLimit

  useEffect(() => {
    setVolunteerLimit(VOLUNTEER_PAGE_SIZE)
    if (volunteerScrollRef.current) {
      volunteerScrollRef.current.scrollTop = 0
    }
  }, [debouncedVolunteer])

  useEffect(() => {
    if (!hasMoreVolunteers || volunteerList.loading) return
    const root = volunteerScrollRef.current
    const sentinel = volunteerSentinelRef.current
    if (!root || !sentinel) return

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVolunteerLimit((value) => value + VOLUNTEER_PAGE_SIZE)
        }
      },
      { root, rootMargin: '100px' },
    )
    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [hasMoreVolunteers, volunteerList.loading, volunteers.length])

  const selected = useMemo(() => {
    if (volunteers.length === 0) return null
    return volunteers.find((item) => item.id === selectedId) ?? volunteers[0]
  }, [volunteers, selectedId])

  const registry = useResource<GeneratedDocumentPublic[] | DocumentSearchResult[]>(
    () =>
      debouncedRegistry
        ? documents.search(token ?? '', debouncedRegistry, 200)
        : documents.list(token ?? ''),
    `registry:${token}:${debouncedRegistry}`,
  )

  const registryDocs = useMemo(() => registry.data ?? [], [registry.data])
  const visibleRegistryDocs = useMemo(
    () => registryDocs.slice(0, registryVisible),
    [registryDocs, registryVisible],
  )
  const hasMoreRegistryDocs = registryVisible < registryDocs.length

  useEffect(() => {
    setRegistryVisible(REGISTRY_PAGE_SIZE)
    if (registryScrollRef.current) {
      registryScrollRef.current.scrollTop = 0
    }
  }, [debouncedRegistry])

  useEffect(() => {
    if (!hasMoreRegistryDocs) return
    const root = registryScrollRef.current
    const sentinel = registrySentinelRef.current
    if (!root || !sentinel) return

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setRegistryVisible((current) =>
            Math.min(current + REGISTRY_PAGE_SIZE, registryDocs.length),
          )
        }
      },
      { root, rootMargin: '120px' },
    )
    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [hasMoreRegistryDocs, registryDocs.length, visibleRegistryDocs.length])

  const hours = useResource<VolunteerHoursSummary | null>(
    () =>
      selected
        ? documents.hours(token ?? '', selected.id)
        : Promise.resolve(null),
    `hours:${token}:${selected?.id ?? 0}`,
  )

  const consent = useResource<{ consentGiven: boolean; parentName: string } | null>(
    () =>
      selected
        ? documents.parentalConsent(token ?? '', selected.id)
        : Promise.resolve(null),
    `consent:${token}:${selected?.id ?? 0}`,
  )

  if (!token || !user) return null

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[1.35rem] font-semibold tracking-[-0.02em] text-ink">
            {t('staff_title')}
          </h1>
          <p className="mt-1.5 max-w-[70ch] text-[0.84rem] leading-relaxed text-ink-2">
            {t('search_help')}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            icon={<Plus className="size-3.5" aria-hidden="true" />}
            onClick={() => setShowAdd((value) => !value)}
          >
            {t('add_volunteer_expander')}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            icon={<Download className="size-3.5" aria-hidden="true" />}
            onClick={() =>
              void downloadFile(
                '/documents/registry/export.csv',
                token,
                'rospin_registry.csv',
              ).catch((error: unknown) => toast.error(errorMessage(error)))
            }
          >
            {t('export_csv')}
          </Button>
        </div>
      </header>

      {showAdd ? (
        <AddVolunteerPanel
          token={token}
          onCreated={(created) => {
            toast.success(t('add_volunteer_ok', { name: created.name }))
            setShowAdd(false)
            volunteerList.reload()
          }}
        />
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        {/* ---------------- Volunteer picker ---------------- */}
        <Panel
          title={t('select_volunteer')}
          description={t('search_volunteer_placeholder')}
          actions={
            volunteers.length > 0 ? (
              <Pill tone="idle">{formatNumber(volunteers.length, lang)}</Pill>
            ) : null
          }
        >
          <div className="flex flex-col gap-3">
            <label htmlFor="vol-search" className="sr-only">
              {t('search_volunteer_label')}
            </label>
            <div className="relative">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
                aria-hidden="true"
              />
              <input
                id="vol-search"
                value={volunteerQuery}
                onChange={(event) => setVolunteerQuery(event.target.value)}
                placeholder={t('search_volunteer_placeholder')}
                className="h-10 w-full rounded-[10px] border border-white/10 bg-white/[0.03] pr-3 pl-9 text-[0.84rem] text-ink placeholder:text-ink-3/70 hover:border-white/16 focus:border-orb/50 focus:outline-none"
              />
            </div>

            {volunteerList.error ? (
              <ErrorNote message={volunteerList.error} />
            ) : null}

            {volunteerList.loading && volunteers.length === 0 ? (
              <Spinner label={t('loading')} />
            ) : null}

            {!volunteerList.loading && volunteers.length === 0 ? (
              <EmptyState title={t('demo_empty')} />
            ) : null}

            <div
              ref={volunteerScrollRef}
              data-lenis-prevent
              className="max-h-[26rem] overflow-y-auto overscroll-contain rounded-[12px] border border-white/8 bg-white/[0.015] p-2"
            >
              <ul className="flex flex-col gap-1.5">
                {volunteers.map((volunteer) => {
                  const active = volunteer.id === selected?.id
                  return (
                    <li key={volunteer.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(volunteer.id)}
                        aria-pressed={active}
                        className={cx(
                          'flex w-full items-start gap-3 rounded-[10px] border px-3 py-2.5 text-left transition-colors duration-150',
                          active
                            ? 'border-orb/40 bg-orb/[0.07]'
                            : 'border-white/8 bg-white/[0.02] hover:border-white/18',
                        )}
                      >
                        <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full border border-white/12 bg-white/[0.05] font-mono text-[0.56rem] text-orb">
                          {volunteer.name.slice(0, 2).toUpperCase()}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="truncate text-[0.82rem] text-ink">
                              {volunteer.name}
                            </span>
                            {volunteer.is_minor ? (
                              <span className="shrink-0 rounded-full border border-solar/30 px-1.5 py-px font-mono text-[0.5rem] tracking-[0.1em] text-solar uppercase">
                                {t('minor_badge')}
                              </span>
                            ) : null}
                          </span>
                          <span className="mt-0.5 block truncate font-mono text-[0.6rem] text-ink-3">
                            @{volunteer.username} · {branchLabel(volunteer.branch)} ·{' '}
                            {volunteer.roles.map((role) => role.role).join(', ') ||
                              '—'}
                          </span>
                        </span>
                        {active ? (
                          <Check className="size-4 shrink-0 text-orb" aria-hidden="true" />
                        ) : null}
                      </button>
                    </li>
                  )
                })}
              </ul>
              {hasMoreVolunteers ? (
                <div
                  ref={volunteerSentinelRef}
                  className="flex items-center justify-center py-2"
                >
                  <Spinner label={t('loading')} />
                </div>
              ) : null}
            </div>
          </div>
        </Panel>

        {/* ---------------- Generation + hours ---------------- */}
        <div className="flex flex-col gap-5">
          <GeneratePanel
            token={token}
            target={selected}
            coordinators={coordinators.data ?? []}
            defaultCoordinator={user.name}
            onGenerated={(created) => {
              toast.success(
                t('generated_ok', {
                  nums: created.map((doc) => doc.registryNumber).join(', '),
                }),
              )
              sceneChannels.firePulse('generate')
              registry.reload()
            }}
          />

          <HoursPanel
            token={token}
            target={selected}
            summary={hours.data}
            onLogged={(entry) => {
              toast.success(
                t('hours_ok', {
                  hours: entry.hours,
                  name: selected?.name ?? '',
                }),
              )
              hours.reload()
            }}
          />

          {selected?.is_minor ? (
            <ConsentPanel
              token={token}
              target={selected}
              current={consent.data}
              onSaved={() => {
                toast.success(t('consent_ok'))
                consent.reload()
              }}
            />
          ) : null}
        </div>
      </div>

      {/* ---------------- Registry ---------------- */}
      <Panel
        title={t('search_and_registry')}
        description={t('search_help')}
        actions={
          <Pill tone="live">
            {formatNumber(registry.data?.length ?? 0, lang)}
          </Pill>
        }
      >
        <div className="flex flex-col gap-3">
          <label htmlFor="registry-search" className="sr-only">
            {t('search_label')}
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
              aria-hidden="true"
            />
            <input
              id="registry-search"
              value={registryQuery}
              onChange={(event) => setRegistryQuery(event.target.value)}
              placeholder={t('search_placeholder')}
              className="h-10 w-full rounded-[10px] border border-white/10 bg-white/[0.03] pr-3 pl-9 text-[0.84rem] text-ink placeholder:text-ink-3/70 hover:border-white/16 focus:border-orb/50 focus:outline-none"
            />
          </div>

          {debouncedRegistry ? (
            <p className="font-mono text-[0.66rem] tracking-[0.08em] text-ink-3">
              {t('search_count', {
                count: registry.data?.length ?? 0,
                q: debouncedRegistry,
              })}
            </p>
          ) : null}

          {registry.error ? <ErrorNote message={registry.error} /> : null}

          {registry.loading && (registry.data?.length ?? 0) === 0 ? (
            <Spinner label={t('loading')} />
          ) : null}

          {!registry.loading && registryDocs.length === 0 ? (
            <EmptyState title={t('no_docs')} icon={<FileText className="size-5" />} />
          ) : (
            <div
              ref={registryScrollRef}
              data-lenis-prevent
              className="max-h-[32rem] overflow-y-auto overscroll-contain rounded-[12px] border border-white/8 bg-white/[0.015] p-2.5"
            >
              <ul className="flex flex-col gap-2">
                {visibleRegistryDocs.map((doc) => (
                  <RegistryRow
                    key={doc.id}
                    token={token}
                    doc={doc}
                    query={debouncedRegistry || undefined}
                    onChanged={() => registry.reload()}
                  />
                ))}
              </ul>
              {hasMoreRegistryDocs ? (
                <div
                  ref={registrySentinelRef}
                  className="flex items-center justify-center py-2"
                >
                  <Spinner label={t('loading')} />
                </div>
              ) : null}
            </div>
          )}
        </div>
      </Panel>
    </div>
  )
}

/* ------------------------------------------------------------------ *
 * Add volunteer
 * ------------------------------------------------------------------ */

function AddVolunteerPanel({
  token,
  onCreated,
}: {
  token: string
  onCreated: (user: UserPublic) => void
}) {
  const { t } = useLang()
  const [fullName, setFullName] = useState('')
  const [cnp, setCnp] = useState('')
  const [series, setSeries] = useState('')
  const [number, setNumber] = useState('')
  const [address, setAddress] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('2002-05-10')
  const [branch, setBranch] = useState<Branch>('CLUJ_NAPOCA')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [parentName, setParentName] = useState('')
  const [parentContact, setParentContact] = useState('')
  const [parentConsent, setParentConsent] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [link, setLink] = useState<string | null>(null)

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      const created = await documents.createVolunteer(token, {
        full_name: fullName.trim(),
        cnp: cnp.trim(),
        id_document_series: series.trim().toUpperCase(),
        id_document_number: number.trim(),
        address: address.trim(),
        date_of_birth: dateOfBirth,
        branch,
        email: email.trim(),
        phone: phone.trim(),
        parent_name: parentName.trim() || null,
        parent_contact: parentContact.trim() || null,
        parent_consent_given: parentConsent,
      })
      onCreated(created)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  const createLink = async () => {
    setError(null)
    try {
      const created = await documents.onboardingLink(token, branch)
      const url = `${window.location.origin}/?onboarding=${created.token}`
      setLink(url)
    } catch (caught) {
      setError(errorMessage(caught))
    }
  }

  return (
    <Panel
      title={t('add_volunteer_expander')}
      description={t('signup_caption')}
      actions={
        <Button size="sm" variant="ghost" onClick={() => void createLink()}>
          {t('onboarding_link_btn')}
        </Button>
      }
    >
      {link ? (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-[10px] border border-orb/25 bg-orb/[0.06] px-3 py-2.5">
          <ShieldCheck className="size-4 text-orb" aria-hidden="true" />
          <span className="text-[0.76rem] text-ink-2">
            {t('onboarding_link_created')}
          </span>
          <code className="min-w-0 flex-1 truncate font-mono text-[0.72rem] text-orb">
            {link}
          </code>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => void navigator.clipboard?.writeText(link)}
          >
            Copy
          </Button>
        </div>
      ) : null}

      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('full_name')}
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
            required
            maxLength={120}
          />
          <TextInput
            label={t('cnp')}
            value={cnp}
            onChange={(event) => setCnp(event.target.value)}
            required
            maxLength={13}
            inputMode="numeric"
          />
        </div>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('id_series')}
            value={series}
            onChange={(event) => setSeries(event.target.value)}
            required
            maxLength={2}
          />
          <TextInput
            label={t('id_number')}
            value={number}
            onChange={(event) => setNumber(event.target.value)}
            required
            maxLength={9}
          />
        </div>
        <TextInput
          label={t('address')}
          value={address}
          onChange={(event) => setAddress(event.target.value)}
          required
          maxLength={250}
        />
        <div className="grid gap-3.5 sm:grid-cols-3">
          <TextInput
            label={t('dob')}
            type="date"
            value={dateOfBirth}
            onChange={(event) => setDateOfBirth(event.target.value)}
            max={todayIso()}
            min="1900-01-01"
            required
          />
          <TextInput
            label={t('email')}
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            maxLength={254}
          />
          <TextInput
            label={t('phone')}
            type="tel"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            required
            maxLength={24}
          />
        </div>
        <Select
          label={t('branch')}
          value={branch}
          options={BRANCHES.map((value) => ({ value, label: branchLabel(value) }))}
          onChange={(event) => setBranch(event.target.value as Branch)}
        />

        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('parent_name')}
            value={parentName}
            onChange={(event) => setParentName(event.target.value)}
            maxLength={120}
          />
          <TextInput
            label={t('parent_contact')}
            type="email"
            value={parentContact}
            onChange={(event) => setParentContact(event.target.value)}
            maxLength={120}
          />
        </div>
        <Checkbox
          label={t('parent_consent_cb')}
          checked={parentConsent}
          onChange={(event) => setParentConsent(event.target.checked)}
        />

        {error ? <ErrorNote message={error} /> : null}

        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={pending}>
            {t('add_volunteer_btn')}
          </Button>
        </div>
      </form>
    </Panel>
  )
}

/* ------------------------------------------------------------------ *
 * Generate
 * ------------------------------------------------------------------ */

function GeneratePanel({
  token,
  target,
  coordinators,
  defaultCoordinator,
  onGenerated,
}: {
  token: string
  target: UserPublic | null
  coordinators: UserPublic[]
  defaultCoordinator: string
  onGenerated: (created: GeneratedDocumentPublic[]) => void
}) {
  const { t, lang } = useLang()
  const [docType, setDocType] = useState<DocumentType>('FISA_VOLUNTARIAT')
  const [includeAnnexes, setIncludeAnnexes] = useState(true)
  const [allowDuplicate, setAllowDuplicate] = useState(false)
  const [activities, setActivities] = useState('')
  const [competencies, setCompetencies] = useState('')
  const [coordinator, setCoordinator] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const coordinatorOptions = useMemo(() => {
    const names = coordinators.map((entry) => entry.name)
    if (!names.includes(defaultCoordinator)) names.unshift(defaultCoordinator)
    return names.map((name) => ({ value: name, label: name }))
  }, [coordinators, defaultCoordinator])

  const effectiveCoordinator = coordinator || coordinatorOptions[0]?.value || ''

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!target) return
    setPending(true)
    setError(null)
    try {
      const created = await documents.generate(token, {
        docType,
        userId: target.id,
        includeAnnexes,
        allowDuplicate,
        coordinatorName: effectiveCoordinator,
        activitiesSummary: activities.trim() || null,
        competencies: competencies.trim() || null,
      })
      onGenerated(created)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  return (
    <Panel
      title={t('gen_section')}
      actions={
        target ? (
          <Pill tone="solar">{target.name.split(' ')[0]}</Pill>
        ) : null
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <Select
            label={t('doc_type')}
            value={docType}
            options={DOCUMENT_TYPES.map((value) => ({
              value,
              label: docLabel(value, lang),
            }))}
            onChange={(event) => setDocType(event.target.value as DocumentType)}
          />
          <Select
            label={t('coordinator')}
            value={effectiveCoordinator}
            options={coordinatorOptions}
            onChange={(event) => setCoordinator(event.target.value)}
          />
        </div>

        {docType === 'CONTRACT' ? (
          <Checkbox
            label={t('inc_annex_contract')}
            checked={includeAnnexes}
            onChange={(event) => setIncludeAnnexes(event.target.checked)}
          />
        ) : null}
        {docType === 'CERTIFICAT' ? (
          <Checkbox
            label={t('inc_annex_cert')}
            checked={includeAnnexes}
            onChange={(event) => setIncludeAnnexes(event.target.checked)}
          />
        ) : null}
        {docType === 'CONTRACT' ? (
          <Checkbox
            label={t('allow_duplicate_contract')}
            checked={allowDuplicate}
            onChange={(event) => setAllowDuplicate(event.target.checked)}
          />
        ) : null}

        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('activities_opt')}
            value={activities}
            onChange={(event) => setActivities(event.target.value)}
            placeholder="Activități educaționale și organizare evenimente"
          />
          <TextInput
            label={t('competencies_opt')}
            value={competencies}
            onChange={(event) => setCompetencies(event.target.value)}
            placeholder="Comunicare, lucru în echipă, STEM"
          />
        </div>

        {!target ? <Notice>{t('select_volunteer')}</Notice> : null}
        {error ? <ErrorNote message={error} /> : null}

        <div className="flex justify-end">
          <Button
            type="submit"
            variant="primary"
            loading={pending}
            disabled={!target}
          >
            {t('generate_pdf_btn')}
          </Button>
        </div>
      </form>
    </Panel>
  )
}

/* ------------------------------------------------------------------ *
 * Hours
 * ------------------------------------------------------------------ */

function HoursPanel({
  token,
  target,
  summary,
  onLogged,
}: {
  token: string
  target: UserPublic | null
  summary: VolunteerHoursSummary | null
  onLogged: (entry: { hours: number }) => void
}) {
  const { t, lang } = useLang()
  const [activityDate, setActivityDate] = useState(todayIso())
  const [hours, setHours] = useState('2')
  const [description, setDescription] = useState('')
  const [responsibilities, setResponsibilities] = useState('')
  const [competencies, setCompetencies] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!target) return
    if (description.trim().length < 3) {
      setError(t('activity_desc_required'))
      return
    }
    setPending(true)
    setError(null)
    try {
      const entry = await documents.logHours(token, target.id, {
        activityDate,
        hours: Number(hours) || 0,
        activityDescription: description.trim(),
        responsibilities: responsibilities.trim(),
        competenciesAcquired: competencies.trim(),
      })
      onLogged(entry)
      setDescription('')
      setResponsibilities('')
      setCompetencies('')
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  return (
    <Panel
      title={t('hours_section')}
      actions={
        <Pill tone="live">
          {formatNumber(summary?.totalHours ?? 0, lang)} h
        </Pill>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('activity_date')}
            type="date"
            value={activityDate}
            onChange={(event) => setActivityDate(event.target.value)}
            max={todayIso()}
          />
          <TextInput
            label={t('hours_count')}
            type="number"
            min={0.5}
            max={200}
            step={0.5}
            value={hours}
            onChange={(event) => setHours(event.target.value)}
          />
        </div>
        <TextArea
          label={`${t('activity_desc')} *`}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Atelier rachetomodelism Cluj"
        />
        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('responsibilities')}
            value={responsibilities}
            onChange={(event) => setResponsibilities(event.target.value)}
          />
          <TextInput
            label={t('competencies_acq')}
            value={competencies}
            onChange={(event) => setCompetencies(event.target.value)}
          />
        </div>

        {error ? <ErrorNote message={error} /> : null}

        <div className="flex justify-end">
          <Button type="submit" loading={pending} disabled={!target}>
            {t('add_hours_btn')}
          </Button>
        </div>
      </form>

      {summary && summary.entries.length > 0 ? (
        <ul className="mt-4 flex max-h-40 flex-col gap-1.5 overflow-y-auto border-t border-white/8 pt-3">
          {summary.entries
            .slice()
            .reverse()
            .map((entry) => (
              <li
                key={entry.id}
                className="flex items-center justify-between gap-3 rounded-[8px] bg-white/[0.02] px-2.5 py-1.5"
              >
                <span className="truncate text-[0.74rem] text-ink-2">
                  {entry.activityDescription}
                </span>
                <span className="shrink-0 font-mono text-[0.66rem] text-ink-3">
                  {formatDate(entry.activityDate, lang)} · {entry.hours} h
                </span>
              </li>
            ))}
        </ul>
      ) : null}
    </Panel>
  )
}

/* ------------------------------------------------------------------ *
 * Parental consent
 * ------------------------------------------------------------------ */

function ConsentPanel({
  token,
  target,
  current,
  onSaved,
}: {
  token: string
  target: UserPublic
  current: { consentGiven: boolean; parentName: string } | null
  onSaved: () => void
}) {
  const { t } = useLang()
  const [parentName, setParentName] = useState(current?.parentName ?? '')
  const [parentCnp, setParentCnp] = useState('')
  const [parentContact, setParentContact] = useState('')
  const [consentGiven, setConsentGiven] = useState(current?.consentGiven ?? true)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      await documents.saveParentalConsent(token, target.id, {
        parentName: parentName.trim(),
        parentCnp: parentCnp.trim(),
        parentContact: parentContact.trim(),
        consentGiven,
      })
      onSaved()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  return (
    <Panel
      title={t('parent_section')}
      actions={
        current?.consentGiven ? (
          <Pill tone="ok">{t('consent_ok')}</Pill>
        ) : (
          <Pill tone="warn">{t('parent_consent_missing')}</Pill>
        )
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <TextInput
            label={t('parent_name')}
            value={parentName}
            onChange={(event) => setParentName(event.target.value)}
            maxLength={120}
          />
          <TextInput
            label={t('parent_cnp')}
            value={parentCnp}
            onChange={(event) => setParentCnp(event.target.value)}
            maxLength={13}
            inputMode="numeric"
          />
        </div>
        <TextInput
          label={t('parent_contact')}
          type="email"
          value={parentContact}
          onChange={(event) => setParentContact(event.target.value)}
          maxLength={120}
        />
        <Checkbox
          label={t('parent_consent_cb')}
          checked={consentGiven}
          onChange={(event) => setConsentGiven(event.target.checked)}
        />
        {error ? <ErrorNote message={error} /> : null}
        <div className="flex justify-end">
          <Button type="submit" loading={pending} icon={<Hourglass className="size-3.5" />}>
            {t('save_consent_btn')}
          </Button>
        </div>
      </form>
    </Panel>
  )
}

/* ------------------------------------------------------------------ *
 * Registry row
 * ------------------------------------------------------------------ */

function RegistryRow({
  token,
  doc,
  query,
  onChanged,
}: {
  token: string
  doc: GeneratedDocumentPublic | DocumentSearchResult
  query?: string
  onChanged: () => void
}) {
  const { t, lang } = useLang()
  const toast = useToast()
  const [status, setStatus] = useState<ContractStatus>(doc.status)
  const [pending, setPending] = useState(false)
  const snippet = 'snippet' in doc ? doc.snippet : undefined
  const fileRef = useRef<HTMLInputElement>(null)

  const safeName = doc.registryNumber.replace(/\//g, '_')

  const saveStatus = async () => {
    setPending(true)
    try {
      await documents.updateStatus(token, doc.id, status)
      toast.success(t('status_ok', { status: statusLabel(status, lang) }))
      onChanged()
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setPending(false)
    }
  }

  const download = async (highlighted: boolean) => {
    try {
      await downloadFile(
        highlighted ? `/documents/${doc.id}/highlight` : doc.downloadUrl,
        token,
        highlighted
          ? `${safeName}_highlighted.pdf`
          : `${safeName}_${doc.docType.toLowerCase()}.pdf`,
        highlighted && query ? { q: query } : undefined,
      )
      sceneChannels.firePulse('download')
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const preview = async () => {
    try {
      const url = await fetchObjectUrl(
        `/documents/${doc.id}/highlight-preview`,
        token,
        query ? { q: query } : undefined,
      )
      window.open(url, '_blank', 'noopener')
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const uploadSigned = async (file: File) => {
    setPending(true)
    try {
      await documents.signedUpload(token, doc.id, file)
      toast.success(t('doc_card_signed_ok'))
      sceneChannels.firePulse('upload')
      onChanged()
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setPending(false)
    }
  }

  return (
    <li className="rounded-[12px] border border-white/8 bg-white/[0.02] px-3.5 py-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate text-[0.84rem] text-ink">
            {docLabel(doc.docType, lang)}
          </p>
          <p className="mt-0.5 truncate font-mono text-[0.62rem] text-ink-3">
            {doc.registryNumber} · {doc.userName} · v{doc.templateVersion} ·{' '}
            {formatDate(doc.createdAt, lang)}
          </p>
        </div>
        <Pill tone={statusTone(doc.status)}>
          {statusLabel(doc.status, lang)}
        </Pill>
      </div>

      {snippet ? (
        <p className="mt-2 text-[0.74rem] leading-relaxed text-ink-2">{snippet}</p>
      ) : null}

      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="secondary"
          icon={<Download className="size-3.5" aria-hidden="true" />}
          onClick={() => void download(false)}
        >
          {t('download_pdf')}
        </Button>
        {query ? (
          <>
            <Button size="sm" variant="ghost" onClick={() => void download(true)}>
              {t('download_hl_pdf')}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => void preview()}>
              {t('preview_highlights')}
            </Button>
          </>
        ) : null}

        <input
          ref={fileRef}
          type="file"
          accept="application/pdf"
          className="sr-only"
          onChange={(event) => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) void uploadSigned(file)
          }}
        />
        <Button
          size="sm"
          variant="ghost"
          disabled={pending || doc.status === 'SIGNED'}
          icon={<Upload className="size-3.5" aria-hidden="true" />}
          onClick={() => fileRef.current?.click()}
        >
          {t('doc_card_upload_signed')}
        </Button>

        <div className="ml-auto flex items-center gap-2">
          <label htmlFor={`status-${doc.id}`} className="sr-only">
            {t('status_label')}
          </label>
          <select
            id={`status-${doc.id}`}
            value={status}
            onChange={(event) => setStatus(event.target.value as ContractStatus)}
            className="h-8 rounded-[8px] border border-white/10 bg-white/[0.03] px-2 font-mono text-[0.66rem] tracking-[0.06em] text-ink uppercase hover:border-white/20 focus:border-orb/50 focus:outline-none"
          >
            {CONTRACT_STATUSES.map((value) => (
              <option key={value} value={value} className="bg-void-2">
                {statusLabel(value, lang)}
              </option>
            ))}
          </select>
          <Button size="sm" variant="ghost" loading={pending} onClick={() => void saveStatus()}>
            {t('status_save')}
          </Button>
        </div>
      </div>
    </li>
  )
}
