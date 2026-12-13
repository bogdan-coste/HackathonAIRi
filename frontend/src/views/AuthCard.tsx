/**
 * The sign-in instrument panel: demo accounts, password login, and the entry
 * point to registration. One glass card, two tabs, no full-page reload.
 */

import { useMemo, useState } from 'react'
import { ArrowRight, CircleCheckBig } from 'lucide-react'

import { Button, ErrorNote, Pill, Spinner, TextInput, cx } from '../components/ui'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { auth, ApiError } from '../lib/api'
import { useResource } from '../lib/useResource'
import { sceneChannels } from '../lib/scene-director'
import { branchLabel, initials, roleLabel } from '../lib/labels'
import type { DemoUserPublic } from '../lib/types'

type Mode = 'demo' | 'login'

export function AuthCard({ onCreateAccount }: { onCreateAccount: () => void }) {
  const { t, lang } = useLang()
  const { login, demoLogin } = useSession()

  const [mode, setMode] = useState<Mode>('demo')
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const demo = useResource<DemoUserPublic[]>(
    () => auth.demoUsers(),
    'auth-demo-users',
  )

  const demoUsers = useMemo(() => demo.data ?? [], [demo.data])
  const activeUsername = selected ?? demoUsers[0]?.username ?? null
  const demoDisabled = /disabled|dezactivat/i.test(demo.error ?? '')

  const run = async (action: () => Promise<unknown>) => {
    setPending(true)
    setError(null)
    try {
      await action()
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : caught instanceof Error
            ? caught.message
            : String(caught),
      )
    } finally {
      setPending(false)
    }
  }

  const submitLogin = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!identifier.trim() || !password) {
      setError(t('field_required'))
      return
    }
    void run(async () => {
      await login(identifier.trim(), password)
      sceneChannels.fireBoost()
    })
  }

  return (
    <div className="glass-solid rounded-[18px] p-5 shadow-[0_50px_140px_-50px_rgba(0,0,0,0.95)] sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-[0.98rem] font-semibold text-ink">
            {t('hero_auth_badge')}
          </h2>
          <p className="mt-1 text-[0.74rem] text-ink-3">{t('auth_caption')}</p>
        </div>
        <Pill tone="live" dot>
          ROSPIN
        </Pill>
      </div>

      <div
        className="mt-4 inline-flex w-full gap-1 rounded-full border border-white/8 bg-white/[0.02] p-1"
        role="tablist"
        aria-label={t('hero_auth_badge')}
      >
        {(
          [
            ['demo', t('auth_demo')],
            ['login', t('auth_login')],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={mode === value}
            onClick={() => {
              setMode(value)
              setError(null)
            }}
            className={cx(
              'flex-1 rounded-full px-3 py-1.5 text-[0.76rem] font-medium transition-colors duration-150',
              mode === value
                ? 'bg-orb/15 text-orb'
                : 'text-ink-2 hover:bg-white/[0.05] hover:text-ink',
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="mt-4">
        {mode === 'demo' ? (
          <div className="flex flex-col gap-3">
            <p className="text-[0.74rem] leading-relaxed text-ink-3">
              {t('auth_demo_hint')}
            </p>

            {demo.loading ? <Spinner label={t('loading')} /> : null}

            {demo.error ? (
              <ErrorNote
                message={demoDisabled ? t('demo_disabled') : demo.error}
              />
            ) : null}

            {!demo.loading && !demo.error && demoUsers.length === 0 ? (
              <p className="rounded-[10px] border border-solar/25 bg-solar/[0.06] px-3 py-2 text-[0.76rem] text-solar">
                {t('demo_empty')}
              </p>
            ) : null}

            {demoUsers.length > 0 ? (
              <ul
                data-lenis-prevent
                className="flex max-h-[12.5rem] flex-col gap-1.5 overflow-y-auto overscroll-contain pr-1"
              >
                {demoUsers.map((user) => {
                  const active = user.username === activeUsername
                  return (
                    <li key={user.id}>
                      <button
                        type="button"
                        onClick={() => setSelected(user.username)}
                        aria-pressed={active}
                        className={cx(
                          'flex w-full items-center gap-3 rounded-[10px] border px-3 py-2 text-left transition-colors duration-150',
                          active
                            ? 'border-orb/40 bg-orb/[0.07]'
                            : 'border-white/8 bg-white/[0.02] hover:border-white/18 hover:bg-white/[0.04]',
                        )}
                      >
                        <span className="grid size-7 shrink-0 place-items-center rounded-full border border-white/12 bg-white/[0.05] font-mono text-[0.58rem] tracking-[0.06em] text-orb">
                          {initials(user.name)}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="truncate text-[0.8rem] text-ink">
                              {user.name}
                            </span>
                            {user.is_minor ? (
                              <span className="shrink-0 rounded-full border border-solar/30 px-1.5 py-px font-mono text-[0.52rem] tracking-[0.1em] text-solar uppercase">
                                {t('minor_badge')}
                              </span>
                            ) : null}
                          </span>
                          <span className="mt-0.5 block truncate font-mono text-[0.6rem] tracking-[0.04em] text-ink-3">
                            @{user.username} · {branchLabel(user.branch)} ·{' '}
                            {user.roles
                              .map((role) => roleLabel(role.role, lang))
                              .join(', ') || '—'}
                          </span>
                        </span>
                        {active ? (
                          <CircleCheckBig
                            className="size-4 shrink-0 text-orb"
                            aria-hidden="true"
                          />
                        ) : null}
                      </button>
                    </li>
                  )
                })}
              </ul>
            ) : null}

            {error ? <ErrorNote message={error} /> : null}

            <Button
              variant="primary"
              block
              disabled={!activeUsername || pending}
              loading={pending}
              iconRight={
                pending ? undefined : (
                  <ArrowRight className="size-4" aria-hidden="true" />
                )
              }
              onClick={() => {
                if (!activeUsername) return
                // The launch flourish starts before the workspace swaps in, so
                // the 0.7 s boost overlaps the camera follow-through.
                sceneChannels.fireBoost()
                void run(() => demoLogin(activeUsername))
              }}
            >
              {t('demo_button')}
            </Button>
          </div>
        ) : (
          <form onSubmit={submitLogin} className="flex flex-col gap-3" noValidate>
            <TextInput
              label={t('username_or_email')}
              value={identifier}
              onChange={(event) => setIdentifier(event.target.value)}
              placeholder="voluntar"
              autoComplete="username"
            />
            <TextInput
              label={t('password')}
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
            />

            {error ? <ErrorNote message={error} /> : null}

            <Button
              type="submit"
              variant="primary"
              block
              loading={pending}
            >
              {t('login_button')}
            </Button>
          </form>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-white/8 pt-3.5">
        <button
          type="button"
          onClick={onCreateAccount}
          className="rule-draw relative text-[0.76rem] text-ink-2 transition-colors hover:text-orb"
        >
          {t('auth_no_account')}
        </button>
        <span className="telemetry">SSO · 465 km</span>
      </div>
    </div>
  )
}
