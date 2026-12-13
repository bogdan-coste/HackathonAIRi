/**
 * ExpensesView — deconturi.
 *
 * A VOLUNTAR/ADMIN submits a claim; coordinators and finance approve or reject
 * it; finance marks it paid. Amounts, IBANs and dates keep the instrument's
 * mono voice, and solar gold is reserved for the decision buttons.
 */

import { useState } from 'react'
import type { FormEvent } from 'react'

import { Building, Check, Clock, Send, UserRound, Wallet, X } from 'lucide-react'

import {
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Panel,
  Pill,
  Select,
  Spinner,
  Stat,
  TextArea,
  TextInput,
} from '../components/ui'
import type { PillTone } from '../components/ui'
import { platform } from '../lib/api'
import type { MessageKey } from '../lib/i18n'
import { branchLabel, formatDate, formatMoney, formatNumber } from '../lib/labels'
import { sceneChannels } from '../lib/scene-director'
import { BRANCHES } from '../lib/types'
import type { Branch, ExpensePublic, ExpenseStatus } from '../lib/types'
import { useAction, useResource } from '../lib/useResource'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'

const STATUS_KEY: Record<ExpenseStatus, MessageKey> = {
  SUBMITTED: 'exp_status_submitted',
  APPROVED: 'exp_status_approved',
  PAID: 'exp_status_paid',
  REJECTED: 'exp_status_rejected',
}

const STATUS_TONE: Record<ExpenseStatus, PillTone> = {
  SUBMITTED: 'live',
  APPROVED: 'ok',
  PAID: 'ok',
  REJECTED: 'bad',
}

function isBranch(value: string): value is Branch {
  return (BRANCHES as readonly string[]).includes(value)
}

/**
 * The API masks the IBAN for everyone but the owner and FINANCIAR/ADMIN; mask
 * again only if a full value ever reaches a viewer who should not read it.
 */
function displayIban(raw: string, reveal: boolean): string {
  const value = raw.trim()
  if (!value) return '—'
  if (reveal || value.includes('*')) return value
  const compact = value.replace(/\s+/g, '')
  if (compact.length <= 8) return '••••'
  return `${compact.slice(0, 4)} •••• ${compact.slice(-4)}`
}

export function ExpensesView() {
  const { lang, t } = useLang()
  const toast = useToast()
  const { token, user, hasRole } = useSession()

  const claimsResource = useResource(
    () => (token ? platform.expenses(token) : Promise.resolve<ExpensePublic[]>([])),
    `expenses:${token ?? 'anonymous'}`,
  )
  const submitAction = useAction()
  const decideAction = useAction()

  const [amount, setAmount] = useState('')
  const [iban, setIban] = useState('')
  const [description, setDescription] = useState('')
  const [branch, setBranch] = useState<Branch>(
    () => user?.branch ?? BRANCHES[0],
  )
  const [liveMessage, setLiveMessage] = useState('')
  const [busyClaimId, setBusyClaimId] = useState<number | null>(null)

  const claims = claimsResource.data ?? []
  const pendingCount = claims.filter((claim) => claim.status === 'SUBMITTED').length
  const paidTotal = claims
    .filter((claim) => claim.status === 'PAID')
    .reduce((total, claim) => total + claim.amount, 0)

  const canSubmit = hasRole('VOLUNTAR', 'ADMIN')
  const canDecide = hasRole('COORDONATOR_FILIALA', 'FINANCIAR', 'ADMIN')
  const canPay = hasRole('FINANCIAR', 'ADMIN')

  const branchOptions = BRANCHES.map((value) => ({
    value,
    label: branchLabel(value),
  }))

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return

    const amountValue = Number(amount)
    const compactIban = iban.replace(/\s+/g, '').toUpperCase()
    if (!Number.isFinite(amountValue) || amountValue < 1) return
    if (description.trim().length < 3) return
    if (compactIban.length < 12) return

    const created = await submitAction.run(() =>
      platform.createExpense(token, {
        amount: amountValue,
        description: description.trim(),
        iban: compactIban,
        branch,
      }),
    )
    if (!created) return

    sceneChannels.firePulse('generate')
    setLiveMessage(t('exp_submitted_ok'))
    toast.success(t('exp_submitted_ok'))
    setAmount('')
    setIban('')
    setDescription('')
    claimsResource.reload()
  }

  async function handleDecision(
    claim: ExpensePublic,
    action: 'approve' | 'reject' | 'pay',
  ) {
    if (!token) return
    setBusyClaimId(claim.id)
    const updated = await decideAction.run(() =>
      platform.decideExpense(token, claim.id, action),
    )
    setBusyClaimId(null)
    if (!updated) return

    const message = `${t(STATUS_KEY[updated.status])} · ${formatMoney(
      updated.amount,
      lang,
    )}`
    setLiveMessage(message)
    toast.info(message)
    claimsResource.reload()
  }

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[1.55rem] font-semibold leading-tight tracking-[-0.02em] text-ink">
            {t('exp_title')}
          </h1>
          <p className="mt-1.5 max-w-[68ch] text-[0.85rem] leading-relaxed text-ink-2">
            {t('exp_caption')}
          </p>
        </div>
        {claimsResource.data && pendingCount > 0 ? (
          <Pill tone="live" dot>
            {`${t('exp_status_submitted')} · ${formatNumber(pendingCount, lang)}`}
          </Pill>
        ) : null}
      </header>

      {claimsResource.data ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Stat label={t('exp_title')} value={formatNumber(claims.length, lang)} />
          <Stat
            label={t('exp_status_submitted')}
            value={formatNumber(pendingCount, lang)}
            tone={pendingCount > 0 ? 'live' : 'default'}
          />
          <div className="col-span-2 sm:col-span-1">
            <Stat
              label={t('exp_status_paid')}
              value={formatMoney(paidTotal, lang)}
              tone="solar"
            />
          </div>
        </div>
      ) : null}

      {canSubmit ? (
        <Panel title={t('exp_new')} id="expense-new">
          <form onSubmit={handleSubmit} className="grid gap-4 sm:grid-cols-2">
            <TextInput
              label={t('exp_amount')}
              type="number"
              min={1}
              max={50000}
              step="0.01"
              inputMode="decimal"
              required
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
            />
            <TextInput
              label={t('exp_iban')}
              required
              minLength={12}
              maxLength={34}
              autoComplete="off"
              spellCheck={false}
              value={iban}
              onChange={(event) => setIban(event.target.value)}
            />
            <TextArea
              label={t('exp_desc')}
              required
              minLength={3}
              maxLength={300}
              className="sm:col-span-2"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
            <Select
              label={t('branch')}
              options={branchOptions}
              value={branch}
              onChange={(event) =>
                setBranch(
                  isBranch(event.target.value) ? event.target.value : BRANCHES[0],
                )
              }
            />
            <div className="flex items-end">
              <Button
                type="submit"
                variant="primary"
                block
                loading={submitAction.pending}
                icon={<Send className="size-4" aria-hidden="true" />}
              >
                {t('exp_submit')}
              </Button>
            </div>
            {submitAction.error ? (
              <div className="sm:col-span-2">
                <ErrorNote message={submitAction.error} />
              </div>
            ) : null}
          </form>
        </Panel>
      ) : null}

      <section aria-label={t('exp_title')} className="flex flex-col gap-2.5">
        <div
          role="status"
          aria-live="polite"
          className={
            liveMessage
              ? 'text-[0.78rem] leading-relaxed text-orb'
              : 'sr-only'
          }
        >
          {liveMessage}
        </div>

        {claimsResource.loading ? <Spinner label={t('loading')} /> : null}
        {claimsResource.error ? (
          <ErrorNote message={claimsResource.error} />
        ) : null}
        {decideAction.error ? <ErrorNote message={decideAction.error} /> : null}

        {!claimsResource.loading &&
        !claimsResource.error &&
        claims.length === 0 ? (
          <EmptyState
            title={t('exp_empty')}
            icon={<Wallet className="size-6" aria-hidden="true" />}
          />
        ) : null}

        <ul className="flex flex-col gap-2.5">
          {claims.map((claim) => {
            const ownClaim = claim.userId === user?.id
            const showApprove =
              canDecide && claim.status === 'SUBMITTED' && !ownClaim
            const showPay = canPay && claim.status === 'APPROVED' && !ownClaim
            const busy = busyClaimId === claim.id

            return (
              <Card as="li" key={claim.id} className="px-4 py-3.5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[0.9rem] font-medium leading-snug text-ink">
                      {claim.description}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.74rem] text-ink-3">
                      <span className="inline-flex items-center gap-1.5">
                        <UserRound
                          className="size-3.5 shrink-0"
                          aria-hidden="true"
                        />
                        {claim.userName}
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <Building
                          className="size-3.5 shrink-0"
                          aria-hidden="true"
                        />
                        {branchLabel(claim.branch)}
                      </span>
                      <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
                        <Clock
                          className="size-3.5 shrink-0"
                          aria-hidden="true"
                        />
                        {formatDate(claim.createdAt, lang)}
                      </span>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    <span className="font-mono text-[0.95rem] tabular-nums text-ink">
                      {formatMoney(claim.amount, lang)}
                    </span>
                    <Pill
                      tone={STATUS_TONE[claim.status]}
                      dot={claim.status === 'SUBMITTED'}
                    >
                      {t(STATUS_KEY[claim.status])}
                    </Pill>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-white/8 pt-3">
                  <span className="inline-flex min-w-0 items-center gap-1.5">
                    <Wallet
                      className="size-3.5 shrink-0 text-ink-3"
                      aria-hidden="true"
                    />
                    <span className="truncate font-mono text-[0.72rem] tracking-[0.02em] text-ink-3">
                      {displayIban(
                        claim.iban,
                        claim.userId === user?.id ||
                          hasRole('FINANCIAR', 'ADMIN'),
                      )}
                    </span>
                  </span>

                  {showApprove ? (
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="primary"
                        loading={busy}
                        icon={<Check className="size-3.5" aria-hidden="true" />}
                        onClick={() => {
                          void handleDecision(claim, 'approve')
                        }}
                      >
                        {t('exp_approve')}
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={busy}
                        icon={<X className="size-3.5" aria-hidden="true" />}
                        onClick={() => {
                          void handleDecision(claim, 'reject')
                        }}
                      >
                        {t('exp_reject')}
                      </Button>
                    </div>
                  ) : showPay ? (
                    <Button
                      size="sm"
                      variant="primary"
                      loading={busy}
                      icon={<Check className="size-3.5" aria-hidden="true" />}
                      onClick={() => {
                        void handleDecision(claim, 'pay')
                      }}
                    >
                      {t('exp_pay')}
                    </Button>
                  ) : null}
                </div>
              </Card>
            )
          })}
        </ul>
      </section>
    </div>
  )
}
