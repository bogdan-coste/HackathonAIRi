/**
 * GDPR signup. Mirrors `POST /auth/signup` field for field (the backend uses
 * snake_case here) and only reveals the guardian block for under-16s, which is
 * the same rule the API enforces (`gdpr_account_consent_under_age`).
 */

import { useMemo, useState } from 'react'

import { Button, ErrorNote, Select, TextInput } from './ui'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { useToast } from '../state/toast'
import { errorMessage } from '../lib/useResource'
import { ageOn, todayIso } from '../lib/labels'
import { BRANCHES } from '../lib/types'
import type { Branch } from '../lib/types'
import { branchLabel } from '../lib/labels'

const BRANCH_OPTIONS = BRANCHES.map((branch) => ({
  value: branch,
  label: branchLabel(branch),
}))

interface FormState {
  fullName: string
  cnp: string
  series: string
  number: string
  address: string
  dateOfBirth: string
  branch: Branch
  email: string
  phone: string
  username: string
  password: string
  confirm: string
  parentName: string
  parentCnp: string
  parentContact: string
  parentConsent: boolean
}

const INITIAL: FormState = {
  fullName: '',
  cnp: '',
  series: '',
  number: '',
  address: '',
  dateOfBirth: '2005-01-01',
  branch: 'CLUJ_NAPOCA',
  email: '',
  phone: '',
  username: '',
  password: '',
  confirm: '',
  parentName: '',
  parentCnp: '',
  parentContact: '',
  parentConsent: false,
}

export function SignupForm({ onDone }: { onDone: () => void }) {
  const { t } = useLang()
  const { signup, login } = useSession()
  const toast = useToast()
  const [form, setForm] = useState<FormState>(INITIAL)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const needsGuardian = useMemo(
    () => ageOn(form.dateOfBirth) < 16,
    [form.dateOfBirth],
  )

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }))
  }

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)

    if (form.password !== form.confirm) {
      setError(t('passwords_mismatch'))
      return
    }
    if (!/^\d{13}$/.test(form.cnp.trim())) {
      setError(t('cnp_invalid'))
      return
    }

    setPending(true)
    try {
      await signup({
        full_name: form.fullName.trim(),
        cnp: form.cnp.trim(),
        id_document_series: form.series.trim().toUpperCase(),
        id_document_number: form.number.trim(),
        address: form.address.trim(),
        date_of_birth: form.dateOfBirth,
        branch: form.branch,
        email: form.email.trim(),
        phone: form.phone.trim(),
        username: form.username.trim(),
        password: form.password,
        parent_name: form.parentName.trim() || null,
        parent_cnp: form.parentCnp.trim() || null,
        parent_contact: form.parentContact.trim() || null,
        parent_consent_given: form.parentConsent,
      })
      // Sign the new account straight in — the API returns a token on login.
      try {
        await login(form.username.trim(), form.password)
      } catch {
        toast.success(t('signup_ok'))
        onDone()
        return
      }
      onDone()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-3.5" noValidate>
      <div className="grid gap-3.5 sm:grid-cols-2">
        <TextInput
          label={t('full_name')}
          value={form.fullName}
          onChange={(event) => set('fullName', event.target.value)}
          placeholder="Ana Popescu"
          autoComplete="name"
          required
          maxLength={120}
        />
        <TextInput
          label={t('cnp')}
          value={form.cnp}
          onChange={(event) => set('cnp', event.target.value)}
          placeholder="2990101123457"
          inputMode="numeric"
          required
          maxLength={13}
          hint="13 cifre"
        />
      </div>

      <div className="grid gap-3.5 sm:grid-cols-2">
        <TextInput
          label={t('id_series')}
          value={form.series}
          onChange={(event) => set('series', event.target.value)}
          placeholder="CJ"
          required
          maxLength={2}
        />
        <TextInput
          label={t('id_number')}
          value={form.number}
          onChange={(event) => set('number', event.target.value)}
          placeholder="123456"
          required
          maxLength={9}
        />
      </div>

      <TextInput
        label={t('address')}
        value={form.address}
        onChange={(event) => set('address', event.target.value)}
        placeholder="Str. Florilor 12, Cluj-Napoca, Cluj"
        autoComplete="street-address"
        required
        maxLength={250}
      />

      <div className="grid gap-3.5 sm:grid-cols-2">
        <TextInput
          label={t('dob')}
          type="date"
          value={form.dateOfBirth}
          onChange={(event) => set('dateOfBirth', event.target.value)}
          max={todayIso()}
          min="1900-01-01"
          required
        />
        <Select
          label={t('branch')}
          value={form.branch}
          options={BRANCH_OPTIONS}
          onChange={(event) => set('branch', event.target.value as Branch)}
        />
      </div>

      <div className="grid gap-3.5 sm:grid-cols-2">
        <TextInput
          label={t('email')}
          type="email"
          value={form.email}
          onChange={(event) => set('email', event.target.value)}
          placeholder="ana.popescu@example.com"
          autoComplete="email"
          required
          maxLength={254}
        />
        <TextInput
          label={t('phone')}
          type="tel"
          value={form.phone}
          onChange={(event) => set('phone', event.target.value)}
          placeholder="+40712345678"
          autoComplete="tel"
          required
          maxLength={24}
        />
      </div>

      <TextInput
        label={t('username')}
        value={form.username}
        onChange={(event) => set('username', event.target.value)}
        placeholder="anapopescu"
        autoComplete="username"
        required
        maxLength={32}
      />

      <div className="grid gap-3.5 sm:grid-cols-2">
        <TextInput
          label={t('password')}
          type="password"
          value={form.password}
          onChange={(event) => set('password', event.target.value)}
          autoComplete="new-password"
          required
          maxLength={128}
        />
        <TextInput
          label={t('confirm_password')}
          type="password"
          value={form.confirm}
          onChange={(event) => set('confirm', event.target.value)}
          autoComplete="new-password"
          required
          maxLength={128}
        />
      </div>

      {needsGuardian ? (
        <fieldset className="flex flex-col gap-3 rounded-[12px] border border-solar/25 bg-solar/[0.04] p-3.5">
          <legend className="px-1 text-[0.72rem] font-medium text-solar">
            {t('parent_section')}
          </legend>
          <div className="grid gap-3.5 sm:grid-cols-2">
            <TextInput
              label={t('parent_name')}
              value={form.parentName}
              onChange={(event) => set('parentName', event.target.value)}
              maxLength={120}
            />
            <TextInput
              label={t('parent_cnp')}
              value={form.parentCnp}
              onChange={(event) => set('parentCnp', event.target.value)}
              maxLength={13}
              inputMode="numeric"
            />
          </div>
          <TextInput
            label={t('parent_contact')}
            type="email"
            value={form.parentContact}
            onChange={(event) => set('parentContact', event.target.value)}
            placeholder="parinte@example.com"
            maxLength={120}
          />
          <label className="flex cursor-pointer items-center gap-2.5 text-[0.8rem] text-ink">
            <input
              type="checkbox"
              checked={form.parentConsent}
              onChange={(event) => set('parentConsent', event.target.checked)}
              className="size-4 cursor-pointer appearance-none rounded-[4px] border border-white/25 bg-white/[0.03] checked:border-orb checked:bg-orb"
            />
            {t('parent_consent_cb')}
          </label>
        </fieldset>
      ) : null}

      {error ? <ErrorNote message={error} /> : null}

      <p className="text-[0.72rem] leading-relaxed text-ink-3">
        {t('signup_caption')}
      </p>

      <Button type="submit" variant="primary" loading={pending} block>
        {t('signup_button')}
      </Button>
    </form>
  )
}
