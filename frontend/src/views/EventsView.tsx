/**
 * EventsView — evenimente & check-in QR.
 *
 * Coordinators create an event and receive a QR code; event staff scan that
 * code plus a participant id to record attendance (+15 points, idempotent).
 * The created code is the panel's one highlighted readout.
 */

import { useState } from 'react'
import type { FormEvent } from 'react'

import { CalendarDays, Check, Hash, MapPin, Sparkles } from 'lucide-react'

import {
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Panel,
  Pill,
  Select,
  Spinner,
  TextInput,
} from '../components/ui'
import { platform } from '../lib/api'
import { branchLabel, formatDate, formatNumber, todayIso } from '../lib/labels'
import { useAction, useResource } from '../lib/useResource'
import { BRANCHES } from '../lib/types'
import type { Branch, EventPublic } from '../lib/types'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'

function isBranch(value: string): value is Branch {
  return (BRANCHES as readonly string[]).includes(value)
}

export function EventsView() {
  const { lang, t } = useLang()
  const toast = useToast()
  const { token, user, hasRole } = useSession()

  const eventsResource = useResource(
    () => (token ? platform.events(token) : Promise.resolve<EventPublic[]>([])),
    `events:${token ?? 'anonymous'}`,
  )
  const createAction = useAction()
  const checkinAction = useAction()

  const [title, setTitle] = useState('')
  const [eventDate, setEventDate] = useState(todayIso())
  const [branch, setBranch] = useState<Branch>(
    () => user?.branch ?? BRANCHES[0],
  )
  const [createdEvent, setCreatedEvent] = useState<EventPublic | null>(null)
  const [qrCode, setQrCode] = useState('')
  const [participantId, setParticipantId] = useState('')
  const [checkinMessage, setCheckinMessage] = useState('')

  const events = eventsResource.data ?? []
  const totalCheckins = events.reduce(
    (total, event) => total + event.checkinsCount,
    0,
  )

  const canCreate = hasRole('COORDONATOR_FILIALA', 'ADMIN')
  const canScan = hasRole('STAFF_EVENIMENT', 'COORDONATOR_FILIALA', 'ADMIN')

  const branchOptions = BRANCHES.map((value) => ({
    value,
    label: branchLabel(value),
  }))

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return
    if (title.trim().length < 3 || !eventDate) return

    const created = await createAction.run(() =>
      platform.createEvent(token, {
        title: title.trim(),
        eventDate,
        branch,
      }),
    )
    if (!created) return

    setCreatedEvent(created)
    setTitle('')
    // Pre-fill the scanner so the organiser can check people in immediately.
    setQrCode(created.qrCode)
    toast.success(`${t('evt_qr')}: ${created.qrCode}`)
    eventsResource.reload()
  }

  async function handleCheckin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    const code = qrCode.trim().toUpperCase()
    const attendee = Number(participantId)
    if (code.length < 4) return
    if (!Number.isInteger(attendee) || attendee < 1) return

    const result = await checkinAction.run(() =>
      platform.checkin(token, code, attendee),
    )
    if (!result) return

    const message = result.pointsAwarded
      ? t('evt_checkin_ok')
      : t('evt_checkin_dup')
    setCheckinMessage(message)
    if (result.pointsAwarded) toast.success(message)
    else toast.info(message)
    setParticipantId('')
    eventsResource.reload()
  }

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[1.55rem] font-semibold leading-tight tracking-[-0.02em] text-ink">
            {t('evt_title')}
          </h1>
          <p className="mt-1.5 max-w-[68ch] text-[0.85rem] leading-relaxed text-ink-2">
            {t('evt_caption')}
          </p>
        </div>
        {eventsResource.data ? (
          <Pill tone="live">
            {`${t('evt_checkins')} · ${formatNumber(totalCheckins, lang)}`}
          </Pill>
        ) : null}
      </header>

      {canCreate || canScan ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {canCreate ? (
            <Panel title={t('evt_create')} id="event-create">
              <form onSubmit={handleCreate} className="flex flex-col gap-4">
                <TextInput
                  label={t('evt_title_field')}
                  required
                  minLength={3}
                  maxLength={200}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                />
                <div className="grid gap-4 sm:grid-cols-2">
                  <TextInput
                    label={t('evt_date')}
                    type="date"
                    required
                    value={eventDate}
                    onChange={(event) => setEventDate(event.target.value)}
                  />
                  <Select
                    label={t('branch')}
                    options={branchOptions}
                    value={branch}
                    onChange={(event) =>
                      setBranch(
                        isBranch(event.target.value)
                          ? event.target.value
                          : BRANCHES[0],
                      )
                    }
                  />
                </div>
                <Button
                  type="submit"
                  variant="primary"
                  block
                  loading={createAction.pending}
                  icon={<Sparkles className="size-4" aria-hidden="true" />}
                >
                  {t('evt_create_btn')}
                </Button>
                {createAction.error ? (
                  <ErrorNote message={createAction.error} />
                ) : null}
              </form>

              {createdEvent ? (
                <div
                  role="status"
                  aria-live="polite"
                  className="mt-4 rounded-[14px] border border-orb/30 bg-orb/[0.06] px-4 py-3.5"
                >
                  <span className="telemetry">{t('evt_qr')}</span>
                  <p className="mt-1.5 break-all font-mono text-[1.15rem] leading-tight tracking-[0.06em] tabular-nums text-orb">
                    {createdEvent.qrCode}
                  </p>
                  <p className="mt-1.5 text-[0.75rem] leading-snug text-ink-3">
                    {createdEvent.title} ·{' '}
                    {formatDate(createdEvent.eventDate, lang)}
                  </p>
                </div>
              ) : null}
            </Panel>
          ) : null}

          {canScan ? (
            <Panel title={t('evt_checkin_header')} id="event-checkin">
              <form onSubmit={handleCheckin} className="flex flex-col gap-4">
                <TextInput
                  label={t('evt_checkin_code')}
                  required
                  minLength={4}
                  maxLength={64}
                  autoComplete="off"
                  spellCheck={false}
                  className="font-mono tracking-[0.04em]"
                  value={qrCode}
                  onChange={(event) => setQrCode(event.target.value)}
                />
                <TextInput
                  label={t('evt_checkin_user')}
                  type="number"
                  min={1}
                  step={1}
                  inputMode="numeric"
                  required
                  value={participantId}
                  onChange={(event) => setParticipantId(event.target.value)}
                />
                <Button
                  type="submit"
                  variant="primary"
                  block
                  loading={checkinAction.pending}
                  icon={<Check className="size-4" aria-hidden="true" />}
                >
                  {t('evt_checkin_btn')}
                </Button>
                {checkinAction.error ? (
                  <ErrorNote message={checkinAction.error} />
                ) : null}
                <div
                  role="status"
                  aria-live="polite"
                  className={
                    checkinMessage
                      ? 'text-[0.78rem] leading-relaxed text-ok'
                      : 'sr-only'
                  }
                >
                  {checkinMessage}
                </div>
              </form>
            </Panel>
          ) : null}
        </div>
      ) : null}

      <section aria-label={t('evt_title')} className="flex flex-col gap-2.5">
        {eventsResource.loading ? <Spinner label={t('loading')} /> : null}
        {eventsResource.error ? (
          <ErrorNote message={eventsResource.error} />
        ) : null}

        {!eventsResource.loading &&
        !eventsResource.error &&
        events.length === 0 ? (
          <EmptyState
            title={t('evt_empty')}
            icon={<CalendarDays className="size-6" aria-hidden="true" />}
          />
        ) : null}

        <ul className="flex flex-col gap-2.5">
          {events.map((event) => (
            <Card as="li" key={event.id} className="px-4 py-3.5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-[0.9rem] font-medium leading-snug text-ink">
                    {event.title}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.74rem] text-ink-3">
                    <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
                      <CalendarDays
                        className="size-3.5 shrink-0"
                        aria-hidden="true"
                      />
                      {formatDate(event.eventDate, lang)}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <MapPin
                        className="size-3.5 shrink-0"
                        aria-hidden="true"
                      />
                      {branchLabel(event.branch)}
                    </span>
                  </div>
                </div>
                <div className="shrink-0 text-right">
                  <span className="telemetry">{t('evt_checkins')}</span>
                  <p className="mt-1 font-mono text-[1rem] leading-none tabular-nums text-ink">
                    {formatNumber(event.checkinsCount, lang)}
                  </p>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-white/8 pt-2.5">
                <Hash className="size-3.5 shrink-0 text-ink-3" aria-hidden="true" />
                <span className="telemetry">{t('evt_qr')}</span>
                <span className="font-mono text-[0.72rem] tracking-[0.04em] tabular-nums text-orb">
                  {event.qrCode}
                </span>
              </div>
            </Card>
          ))}
        </ul>
      </section>
    </div>
  )
}
