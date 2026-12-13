/** The left instrument rail. Icons only below xl so the workspace stays wide. */

import { Wordmark } from './Brand'
import { cx } from './ui'
import type { NavItem, NavKey } from './nav-items'
import { useLang } from '../state/lang'

export function NavRail({
  items,
  active,
  onSelect,
}: {
  items: NavItem[]
  active: NavKey
  onSelect: (key: NavKey) => void
}) {
  const { t } = useLang()

  return (
    <aside className="sticky top-0 hidden h-svh w-[4.75rem] shrink-0 flex-col border-r border-white/8 bg-void/55 backdrop-blur-xl lg:flex xl:w-[15rem]">
      <div className="flex h-16 items-center px-4 xl:px-5">
        <span className="xl:hidden">
          <Wordmark compact />
        </span>
        <span className="hidden xl:block">
          <Wordmark />
        </span>
      </div>

      <nav aria-label={t('app_suffix')} className="flex-1 px-2.5 py-3 xl:px-3">
        <ul className="flex flex-col gap-1">
          {items.map((item) => {
            const Icon = item.icon
            const selected = item.key === active
            return (
              <li key={item.key}>
                <button
                  type="button"
                  onClick={() => onSelect(item.key)}
                  aria-current={selected ? 'page' : undefined}
                  title={t(item.labelKey)}
                  className={cx(
                    'group relative flex w-full items-center gap-3 rounded-[10px] px-3 py-2.5 text-left transition-colors duration-150',
                    selected
                      ? 'bg-orb/[0.09] text-orb'
                      : 'text-ink-2 hover:bg-white/[0.05] hover:text-ink',
                  )}
                >
                  {selected ? (
                    <span
                      className="absolute inset-y-1.5 left-0 w-[2px] rounded-full bg-orb"
                      aria-hidden="true"
                    />
                  ) : null}
                  <Icon className="size-[1.05rem] shrink-0" aria-hidden="true" />
                  <span className="hidden truncate text-[0.82rem] xl:block">
                    {t(item.labelKey)}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      </nav>

      <div className="hidden px-4 pb-4 xl:block">
        <p className="telemetry leading-relaxed">
          ROSPIN-SAT-1
          <br />
          SSO 465 km · 36 m/px
        </p>
      </div>
    </aside>
  )
}

/** Compact horizontal nav for small screens. */
export function NavStrip({
  items,
  active,
  onSelect,
}: {
  items: NavItem[]
  active: NavKey
  onSelect: (key: NavKey) => void
}) {
  const { t } = useLang()

  return (
    <nav
      aria-label={t('app_suffix')}
      className="sticky top-16 z-30 border-b border-white/8 bg-void/70 backdrop-blur-xl lg:hidden"
    >
      <ul className="flex gap-1 overflow-x-auto px-3 py-2">
        {items.map((item) => {
          const Icon = item.icon
          const selected = item.key === active
          return (
            <li key={item.key} className="shrink-0">
              <button
                type="button"
                onClick={() => onSelect(item.key)}
                aria-current={selected ? 'page' : undefined}
                className={cx(
                  'flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[0.74rem] whitespace-nowrap transition-colors duration-150',
                  selected
                    ? 'border-orb/35 bg-orb/12 text-orb'
                    : 'border-white/8 bg-white/[0.02] text-ink-2 hover:text-ink',
                )}
              >
                <Icon className="size-3.5" aria-hidden="true" />
                {t(item.labelKey)}
              </button>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
