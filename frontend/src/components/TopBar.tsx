/**
 * The top mission bar: who you are, which branch you fly with, the language
 * switch, and the way out.
 */

import { LogOut, MapPin } from 'lucide-react'

import { LangToggle } from './LangToggle'
import { Pill, cx } from './ui'
import { useLang } from '../state/lang'
import { useSession } from '../state/session'
import { branchLabel, firstName, roleLabel } from '../lib/labels'

export function TopBar({ onSignOut }: { onSignOut: () => void }) {
  const { t, lang } = useLang()
  const { user, roles } = useSession()

  if (!user) return null

  const roleList = [...roles].map((role) => roleLabel(role, lang))

  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-3 border-b border-white/8 bg-void/60 px-4 backdrop-blur-xl sm:px-6 lg:px-8">
      <div className="min-w-0 flex-1">
        <p className="truncate text-[0.95rem] font-medium text-ink">
          {t('hero_welcome', { name: firstName(user.name) })}
        </p>
        <p className="mt-0.5 hidden truncate font-mono text-[0.6rem] tracking-[0.08em] text-ink-3 uppercase sm:block">
          {roleList.join(' · ') || '—'}
        </p>
      </div>

      <Pill tone="solar" className="hidden shrink-0 sm:inline-flex">
        <MapPin className="size-3" aria-hidden="true" />
        {branchLabel(user.branch)}
      </Pill>

      <div className="flex shrink-0 items-center gap-2">
        <LangToggle />
        <button
          type="button"
          onClick={onSignOut}
          aria-label={t('logout')}
          title={t('logout')}
          className={cx(
            'grid size-9 place-items-center rounded-[10px] border border-white/10 bg-white/[0.03]',
            'text-ink-2 transition-colors duration-150 hover:border-bad/40 hover:bg-bad/10 hover:text-bad',
          )}
        >
          <LogOut className="size-4" aria-hidden="true" />
        </button>
      </div>
    </header>
  )
}
