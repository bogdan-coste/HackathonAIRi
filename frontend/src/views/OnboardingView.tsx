/**
 * Public self-enrolment page reached from `/?onboarding=<token>`.
 *
 * The token is issued by staff through `POST /documents/onboarding-links`; the
 * form posts to `POST /documents/onboarding/{token}` and needs no session.
 */

import { useMemo, useState } from 'react'
import { ArrowLeft, CircleCheckBig } from 'lucide-react'

import { BrandMark } from '../components/Brand'
import { LangToggle } from '../components/LangToggle'
import { Button, ErrorNote, Select, TextInput } from '../components/ui'
import { documents } from '../lib/api'
import { BRANCHES } from '../lib/types'
import type { Branch } from '../lib/types'
import { ageOn, branchLabel, todayIso } from '../lib/labels'
import { useLang } from '../state/lang'
import { errorMessage } from '../lib/useResource'

export function OnboardingView({ token }: { token: string }) {
  const { t } = useLang()
  const [done, setDone] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [fullName, setFullName] = useState('')
  const [cnp, setCnp] = useState('')
  const [series, setSeries] = useState('')
  const [number, setNumber] = useState('')
  const [address, setAddress] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('2005-01-01')
  const [branch, setBranch] = useState<Branch>('CLUJ_NAPOCA')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [parentName, setParentName] = useState('')
  const [parentContact, setParentContact] = useState('')
  const [parentConsent, setParentConsent] = useState(false)

  const needsGuardian = useMemo(() => ageOn(dateOfBirth) < 18, [dateOfBirth])

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)
    setPending(true)
    try {
      await documents.onboardingSubmit(token, {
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
      setDone(true)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="mx-auto flex min-h-svh w-full max-w-[1440px] flex-col px-5 sm:px-8 lg:px-12">
      <header className="flex items-center justify-between gap-4 py-5">
        <span className="flex items-center gap-3">
          <BrandMark className="size-7" />
          <span className="text-[0.9rem] font-semibold tracking-[0.16em] text-ink">
            ROSPIN
          </span>
        </span>
        <LangToggle />
      </header>

      <div className="grid flex-1 items-start gap-10 pb-16 lg:grid-cols-[0.85fr_1.15fr] lg:gap-16">
        <div className="pt-6">
          <p className="telemetry text-orb/80">{t('hero_auth_badge')}</p>
          <h1 className="mt-3 max-w-[20ch] text-[clamp(1.7rem,3.4vw,2.6rem)] leading-[1.04] font-semibold tracking-[-0.03em] text-ink">
            {t('onboarding_page_title')}
          </h1>
          <p className="mt-4 max-w-[44ch] text-[0.9rem] leading-relaxed text-ink-2">
            {t('parent_section')}
          </p>
        </div>

        <div className="glass-solid rounded-[18px] p-5 shadow-[0_50px_140px_-50px_rgba(0,0,0,0.95)] sm:p-6">
          {done ? (
            <div className="flex flex-col items-start gap-4 py-4">
              <span className="grid size-11 place-items-center rounded-full border border-ok/30 bg-ok/10 text-ok">
                <CircleCheckBig className="size-5" aria-hidden="true" />
              </span>
              <p className="max-w-[48ch] text-[0.9rem] leading-relaxed text-ink">
                {t('onboarding_done')}
              </p>
              <a
                href={window.location.pathname}
                className="inline-flex items-center gap-1.5 text-[0.8rem] text-orb transition-colors hover:text-ink"
              >
                <ArrowLeft className="size-3.5" aria-hidden="true" />
                {t('onboarding_back')}
              </a>
            </div>
          ) : (
            <form onSubmit={submit} className="flex flex-col gap-3.5" noValidate>
              <div className="grid gap-3.5 sm:grid-cols-2">
                <TextInput
                  label={t('full_name')}
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="Ana Popescu"
                  autoComplete="name"
                  required
                  maxLength={120}
                />
                <TextInput
                  label={t('cnp')}
                  value={cnp}
                  onChange={(event) => setCnp(event.target.value)}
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
                  value={series}
                  onChange={(event) => setSeries(event.target.value)}
                  placeholder="CJ"
                  required
                  maxLength={2}
                />
                <TextInput
                  label={t('id_number')}
                  value={number}
                  onChange={(event) => setNumber(event.target.value)}
                  placeholder="123456"
                  required
                  maxLength={9}
                />
              </div>

              <TextInput
                label={t('address')}
                value={address}
                onChange={(event) => setAddress(event.target.value)}
                placeholder="Str. Florilor 12, Cluj-Napoca, Cluj"
                autoComplete="street-address"
                required
                maxLength={250}
              />

              <div className="grid gap-3.5 sm:grid-cols-2">
                <TextInput
                  label={t('dob')}
                  type="date"
                  value={dateOfBirth}
                  onChange={(event) => setDateOfBirth(event.target.value)}
                  min="1900-01-01"
                  max={todayIso()}
                  required
                />
                <Select
                  label={t('branch')}
                  value={branch}
                  options={BRANCHES.map((value) => ({
                    value,
                    label: branchLabel(value),
                  }))}
                  onChange={(event) => setBranch(event.target.value as Branch)}
                />
              </div>

              <div className="grid gap-3.5 sm:grid-cols-2">
                <TextInput
                  label={t('email')}
                  type="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="ana.popescu@example.com"
                  autoComplete="email"
                  required
                  maxLength={254}
                />
                <TextInput
                  label={t('phone')}
                  type="tel"
                  value={phone}
                  onChange={(event) => setPhone(event.target.value)}
                  placeholder="+40712345678"
                  autoComplete="tel"
                  required
                  maxLength={24}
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
                      value={parentName}
                      onChange={(event) => setParentName(event.target.value)}
                      maxLength={120}
                    />
                    <TextInput
                      label={t('parent_contact')}
                      type="email"
                      value={parentContact}
                      onChange={(event) => setParentContact(event.target.value)}
                      placeholder="parinte@example.com"
                      maxLength={120}
                    />
                  </div>
                  <label className="flex cursor-pointer items-center gap-2.5 text-[0.8rem] text-ink">
                    <input
                      type="checkbox"
                      checked={parentConsent}
                      onChange={(event) => setParentConsent(event.target.checked)}
                      className="size-4 cursor-pointer appearance-none rounded-[4px] border border-white/25 bg-white/[0.03] checked:border-orb checked:bg-orb"
                    />
                    {t('parent_consent_cb')}
                  </label>
                </fieldset>
              ) : null}

              {error ? <ErrorNote message={error} /> : null}

              <Button type="submit" variant="primary" block loading={pending}>
                {t('onboarding_submit_btn')}
              </Button>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}
